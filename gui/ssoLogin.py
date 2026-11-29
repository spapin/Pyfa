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


class LoginSession(wx.Dialog):
    """
    Log in any number of characters, in any order. Each login done in the browser is matched to the character
    pyfa already has (renewing its expired login) or adds it; the list shows what happened. With the local callback
    server, the next login page can open by itself after each login, and several can be open at once.
    """

    def __init__(self, parent):
        from service.esi import Esi
        super().__init__(
            parent, id=wx.ID_ANY, title=_t("Log In Characters"),
            style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER, size=wx.Size(480, 420))
        self.sEsi = Esi.getInstance()
        self.useServer = self.sEsi.startsLoginServer
        # SsoCharacter IDs logged in during this session
        self.loggedInHere = set()

        mainSizer = wx.BoxSizer(wx.VERTICAL)
        intro = wx.StaticText(self, wx.ID_ANY, _t(
            "Log in your characters on the EVE login page, in any order. "
            "Each login renews the matching character below, or adds it if pyfa doesn't have it yet."))
        intro.Wrap(440)
        mainSizer.Add(intro, 0, wx.ALL | wx.EXPAND, 10)

        self.charList = wx.ListCtrl(self, wx.ID_ANY, style=wx.LC_REPORT | wx.LC_SINGLE_SEL)
        self.charList.InsertColumn(0, _t("Character"))
        self.charList.InsertColumn(1, _t("Login"))
        mainSizer.Add(self.charList, 1, wx.LEFT | wx.RIGHT | wx.EXPAND, 10)

        openSizer = wx.BoxSizer(wx.HORIZONTAL)
        self.openBtn = wx.Button(self, wx.ID_ANY, _t("Open Login Page"))
        self.openBtn.SetToolTip(_t("Open the EVE login page in the browser; you can open several"))
        openSizer.Add(self.openBtn, 0, wx.RIGHT, 10)
        self.autoNext = wx.CheckBox(self, wx.ID_ANY, _t("Open the next one after each login"))
        self.autoNext.SetValue(self.useServer)
        openSizer.Add(self.autoNext, 0, wx.ALIGN_CENTER_VERTICAL)
        mainSizer.Add(openSizer, 0, wx.ALL, 10)

        self.pasteCtrl = None
        if not self.useServer:
            # No local server: the login page shows a token to paste back here, once per character
            self.autoNext.Hide()
            hint = wx.StaticText(self, wx.ID_ANY, _t("After each login, paste what the login page shows here:"))
            mainSizer.Add(hint, 0, wx.LEFT | wx.RIGHT, 10)
            pasteSizer = wx.BoxSizer(wx.HORIZONTAL)
            self.pasteCtrl = wx.TextCtrl(self, wx.ID_ANY, "", size=(-1, 50), style=wx.TE_MULTILINE)
            pasteSizer.Add(self.pasteCtrl, 1, wx.EXPAND | wx.RIGHT, 5)
            submitBtn = wx.Button(self, wx.ID_ANY, _t("Submit"))
            submitBtn.Bind(wx.EVT_BUTTON, self.submitPasted)
            pasteSizer.Add(submitBtn, 0, wx.ALIGN_TOP)
            mainSizer.Add(pasteSizer, 0, wx.ALL | wx.EXPAND, 10)

        self.statusText = wx.StaticText(self, wx.ID_ANY, "")
        mainSizer.Add(self.statusText, 0, wx.LEFT | wx.RIGHT | wx.EXPAND, 10)
        mainSizer.Add(self.CreateStdDialogButtonSizer(wx.CLOSE), 0, wx.ALL | wx.EXPAND, 10)
        self.SetSizer(mainSizer)
        self.Layout()
        self.Centre()

        self.openBtn.Bind(wx.EVT_BUTTON, self.openLoginPage)
        self.Bind(wx.EVT_BUTTON, lambda event: self.Close(), id=wx.ID_CLOSE)
        self.Bind(wx.EVT_CLOSE, self.onClose)

        # Logins complete on the callback server's thread; token checks on their own thread
        Esi.loggedIn.connect(self._onLoggedIn)
        Esi.tokenStatusChanged.connect(self._onTokenStatusChanged)
        self.serverAddr = self.sEsi.startServer(0, keepRunning=True) if self.useServer else None

        self.populate()
        if self.remaining():
            wx.CallAfter(self.openLoginPage)

    def remaining(self):
        from service.const import EsiTokenStatus
        return [c for c in self.sEsi.getSsoCharacters() if self.sEsi.tokenStatus(c) == EsiTokenStatus.NEEDS_LOGIN]

    def populate(self):
        from service.const import EsiTokenStatus
        from gui.utils.dark import errorTextColor, themedColor
        labels = {
            EsiTokenStatus.UNKNOWN: _t("Not checked yet"),
            EsiTokenStatus.VALID: _t("OK"),
            EsiTokenStatus.NEEDS_LOGIN: _t("Expired - log in"),
            EsiTokenStatus.ERROR: _t("Error (will retry)"),
        }
        self.charList.DeleteAllItems()
        chars = sorted(self.sEsi.getSsoCharacters(), key=lambda c: (
            self.sEsi.tokenStatus(c) != EsiTokenStatus.NEEDS_LOGIN, c.characterName))
        for index, char in enumerate(chars):
            status = self.sEsi.tokenStatus(char)
            self.charList.InsertItem(index, char.characterName)
            if char.ID in self.loggedInHere:
                self.charList.SetItem(index, 1, _t("Logged in \u2713"))
                self.charList.SetItemTextColour(index, themedColor((0, 128, 0), (110, 220, 110)))
            else:
                self.charList.SetItem(index, 1, labels[status])
                if status == EsiTokenStatus.NEEDS_LOGIN:
                    self.charList.SetItemTextColour(index, errorTextColor())
        self.charList.SetColumnWidth(0, wx.LIST_AUTOSIZE)
        self.charList.SetColumnWidth(1, wx.LIST_AUTOSIZE)

    def openLoginPage(self, event=None):
        if not self:
            return
        webbrowser.open(self.sEsi.get_login_uri(self.serverAddr))
        remaining = len(self.remaining())
        self.statusText.SetLabel(
            _t("Login page opened in the browser: log in any character ({} still expired)").format(remaining)
            if remaining else _t("Login page opened in the browser"))

    def _onLoggedIn(self, character):
        wx.CallAfter(self._loggedIn, character.ID, character.characterName)

    def _onTokenStatusChanged(self, character, status):
        wx.CallAfter(self._refresh)

    def _refresh(self):
        if self:
            self.populate()

    def _loggedIn(self, charID, name):
        if not self:
            return
        self.loggedInHere.add(charID)
        self.populate()
        remaining = len(self.remaining())
        if remaining == 0:
            self.statusText.SetLabel(_t("{} logged in. No expired characters left.").format(name))
        elif self.autoNext.GetValue() and self.autoNext.IsShown():
            self.statusText.SetLabel(_t("{} logged in.").format(name))
            self.openLoginPage()
        else:
            self.statusText.SetLabel(_t("{} logged in, {} still expired.").format(name, remaining))

    def submitPasted(self, event):
        from service.esiAccess import APIException, GenericSsoError
        text = self.pasteCtrl.GetValue().strip()
        if not text:
            return
        try:
            self.sEsi.completeLogin(text)
            self.pasteCtrl.Clear()
        except GenericSsoError as ex:
            pyfalog.error(ex)
            self.statusText.SetLabel(str(ex))
        except APIException as ex:
            pyfalog.error(ex)
            from gui.esiFittings import ESIExceptionHandler
            ESIExceptionHandler(ex)
        except (ValueError, TypeError) as ex:
            pyfalog.error(ex)
            self.statusText.SetLabel(_t("That doesn't look like what the login page shows, please copy it again"))

    def onClose(self, event):
        from service.esi import Esi
        Esi.loggedIn.disconnect(self._onLoggedIn)
        Esi.tokenStatusChanged.disconnect(self._onTokenStatusChanged)
        self.sEsi.stopServer()
        if getattr(LoginSession, '_open', None) is self:
            LoginSession._open = None
        # Modeless dialogs only hide on close by default
        self.Destroy()


def openLoginSession(parent=None):
    """Show the login session window (one at a time)"""
    parent = parent or gui.mainFrame.MainFrame.getInstance()
    existing = getattr(LoginSession, '_open', None)
    if existing:
        existing.Raise()
        return existing
    session = LoginSession(parent)
    LoginSession._open = session
    session.Show()
    return session
