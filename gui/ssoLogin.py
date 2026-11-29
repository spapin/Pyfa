import wx
import gui.mainFrame
import webbrowser
import gui.globalEvents as GE
import config
import time

from logbook import Logger

from service.settings import EsiSettings

pyfalog = Logger(__name__)
_t = wx.GetTranslation


class SsoLogin(wx.Dialog):

    def __init__(self, server: config.ApiServer, start_local_server=True, prompt=None):
        """prompt: optional line shown on top, e.g. which character to pick on the EVE login page"""
        self.mainFrame = gui.mainFrame.MainFrame.getInstance()
        from service.esi import Esi
        extraHeight = 30 if prompt else 0
        super().__init__(
                self.mainFrame, id=wx.ID_ANY, title=_t("SSO Login"), style=wx.DEFAULT_DIALOG_STYLE,
                size=wx.Size(450, 240 + extraHeight) if "wxGTK" in wx.PlatformInfo else wx.Size(400, 240 + extraHeight))

        bSizer1 = wx.BoxSizer(wx.VERTICAL)

        if prompt:
            promptText = wx.StaticText(self, wx.ID_ANY, prompt)
            promptText.SetFont(promptText.GetFont().Bold())
            bSizer1.Add(promptText, 0, wx.LEFT | wx.RIGHT | wx.TOP | wx.EXPAND, 10)

        if start_local_server:
            text = wx.StaticText(self, wx.ID_ANY, _t("Waiting for character login through EVE Single Sign-On."))
            bSizer1.Add(text, 0, wx.ALL | wx.EXPAND, 10)
            bSizer1.Add(wx.StaticLine(self, wx.ID_ANY), 0, wx.EXPAND, 15)
            text = wx.StaticText(self, wx.ID_ANY, _t("If auto-login fails, copy and paste the token provided by pyfa.io"))
            bSizer1.Add(text, 0, wx.ALL | wx.EXPAND, 10)
        elif server.name == "Serenity":
            text = wx.StaticText(self, wx.ID_ANY, _t("Please copy and paste the url when your authorization is completed"))
            bSizer1.Add(text, 0, wx.ALL | wx.EXPAND, 10)

        else:
            text = wx.StaticText(self, wx.ID_ANY, _t("Please copy and paste the token provided by pyfa.io"))
            bSizer1.Add(text, 0, wx.ALL | wx.EXPAND, 10)

        self.ssoInfoCtrl = wx.TextCtrl(self, wx.ID_ANY, wx.EmptyString, wx.DefaultPosition, (-1, -1), style=wx.TE_MULTILINE)
        self.ssoInfoCtrl.SetFont(wx.Font(8, wx.FONTFAMILY_TELETYPE, wx.NORMAL, wx.NORMAL))
        self.ssoInfoCtrl.Layout()
        self.ssoInfoCtrl.Bind(wx.EVT_TEXT, self.OnTextEnter)

        bSizer1.Add(self.ssoInfoCtrl, 1, wx.LEFT | wx.RIGHT | wx.EXPAND, 10)

        self.Esisettings = EsiSettings.getInstance()

        bSizer3 = wx.BoxSizer(wx.VERTICAL)
        bSizer3.Add(wx.StaticLine(self, wx.ID_ANY), 0, wx.BOTTOM | wx.EXPAND, 10)

        bSizer3.Add(self.CreateStdDialogButtonSizer(wx.OK | wx.CANCEL), 0, wx.EXPAND)
        bSizer1.Add(bSizer3, 0, wx.ALL | wx.EXPAND, 10)

        self.SetSizer(bSizer1)
        self.Center()
        self.sEsi = Esi.getInstance()

        serverAddr = self.sEsi.startServer(0) if start_local_server else None
        uri = self.sEsi.get_login_uri(serverAddr)

        if server.name == "Serenity":
            webbrowser.open(config.SSO_LOGOFF_SERENITY)
            time.sleep(1)

        self.okBtn = self.FindWindow(wx.ID_OK)
        self.okBtn.Enable(False)
        # Ensure we clean up once they hit the "OK" button
        self.okBtn.Bind(wx.EVT_BUTTON, self.OnDestroy)

        webbrowser.open(uri)

        self.mainFrame.Bind(GE.EVT_SSO_LOGIN, self.OnLogin)
        # Ensure we clean up if ESC is pressed
        self.Bind(wx.EVT_WINDOW_DESTROY, self.OnDestroy)

    def OnTextEnter(self, event):
        t = event.String.strip()
        if t == "":
            self.okBtn.Enable(False)
        else:
            self.okBtn.Enable(True)
        event.Skip()

    def OnLogin(self, event):
        # This would normally happen if it was logged in via server auto-login. In this case, the modal is done, we effectively want to cancel out
        self.EndModal(wx.ID_CANCEL)
        event.Skip()

    def OnDestroy(self, event):
        # Clean up by unbinding some events and stopping the server
        self.mainFrame.Unbind(GE.EVT_SSO_LOGIN, handler=self.OnLogin)
        if self:
            self.Unbind(wx.EVT_WINDOW_DESTROY, handler=self.OnDestroy)
        self.sEsi.stopServer()
        event.Skip()


def runSsoLogin(prompt=None):
    """
    Log a character in through EVE SSO: show the login dialog and hand its result to the ESI service. Logging in
    a character pyfa already has just renews its tokens. Returns the SsoCharacter which logged in, or None.
    """
    from service.esi import Esi
    from service.esiAccess import APIException, GenericSsoError
    sEsi = Esi.getInstance()
    loggedIn = []

    def onLoggedIn(character):
        # May run on the SSO callback server's thread; only records the result
        loggedIn.append(character)

    Esi.loggedIn.connect(onLoggedIn)
    try:
        with SsoLogin(sEsi.server_base, sEsi.startsLoginServer, prompt=prompt) as dlg:
            # Auto-login (local server) closes the dialog with "cancel" once the login came through
            if dlg.ShowModal() == wx.ID_OK:
                try:
                    sEsi.completeLogin(dlg.ssoInfoCtrl.Value)
                except GenericSsoError as ex:
                    pyfalog.error(ex)
                    with wx.MessageDialog(
                            gui.mainFrame.MainFrame.getInstance(), str(ex), _t("SSO Error"), wx.OK | wx.ICON_ERROR
                    ) as errorDlg:
                        errorDlg.ShowModal()
                except APIException as ex:
                    pyfalog.error(ex)
                    from gui.esiFittings import ESIExceptionHandler
                    ESIExceptionHandler(ex)
    finally:
        Esi.loggedIn.disconnect(onLoggedIn)
    return loggedIn[-1] if loggedIn else None


def logInAgain(ssoChars):
    """
    Renew tokens of characters whose saved login stopped working: one login dialog per character, in a row (EVE
    SSO always asks which character to log in, so each needs its own login). Stops when a dialog is cancelled.
    Returns the characters which still need to log in.
    """
    from service.const import EsiTokenStatus
    from service.esi import Esi
    sEsi = Esi.getInstance()
    total = len(ssoChars)
    for index, char in enumerate(ssoChars, 1):
        if sEsi.tokenStatus(char) == EsiTokenStatus.VALID:
            # e.g. logged in while working on another character in this batch
            continue
        if total > 1:
            prompt = _t("Log in as {name} ({index} of {total})").format(name=char.characterName, index=index, total=total)
        else:
            prompt = _t("Log in as {name}").format(name=char.characterName)
        if runSsoLogin(prompt=prompt) is None:
            break
    return [char for char in ssoChars if sEsi.tokenStatus(char) != EsiTokenStatus.VALID]
