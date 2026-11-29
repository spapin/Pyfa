import contextlib

from utils.events import Signal, runOnMainThread
from logbook import Logger
import threading
import time
import base64
import json
import config
import re

from cryptography.fernet import InvalidToken

import eos.db
from service.const import EsiLoginMethod, EsiSsoMode, EsiTokenStatus
from eos.saveddata.ssocharacter import SsoCharacter
from service.esiAccess import APIException, GenericSsoError
from service.server import StoppableHTTPServer, AuthHandler
from service.settings import EsiSettings
from service.esiAccess import EsiAccess

from requests import Session
from utils.singleton import Singleton

pyfalog = Logger(__name__)


def isLoginRequiredError(error):
    """Whether a failed token refresh means the character has to log in again (vs. a transient failure)"""
    # Stored refresh token can't be decrypted, e.g. the .secret key file was replaced
    if isinstance(error, InvalidToken):
        return True
    if isinstance(error, APIException) and isinstance(error.response, dict):
        message = str(error.response.get('error', ''))
        return message in ('invalid_grant', 'invalid_token') or message.startswith('Token is not valid')
    return False


class EsiTokenValidationThread(threading.Thread):
    """
    Refreshes tokens of given characters in the background. With announce, emits
    Esi.tokenValidationFinished(needLogin=[characters]) at the end.
    """

    def __init__(self, chars, announce=False, knownNeedLogin=()):
        """knownNeedLogin: characters already known to need login (not refreshed again, but announced)"""
        threading.Thread.__init__(self)
        self.name = "EsiTokenValidation"
        self.chars = chars
        self.announce = announce
        self.knownNeedLogin = list(knownNeedLogin)
        self.running = True

    def run(self):
        needLogin = list(self.knownNeedLogin)
        # logging_setup only exists once config.defLogging() ran (not in tests / scripts)
        with config.logging_setup or contextlib.nullcontext():
            try:
                esi = Esi.getInstance()

                for char in self.chars:
                    if not self.running:
                        return

                    pyfalog.info(f"Token expired for {char.characterName}, attempting refresh")
                    try:
                        esi.refresh(char)
                        runOnMainThread(eos.db.save, char)
                        pyfalog.info(f"Successfully refreshed token for {char.characterName}")
                    except Exception as e:
                        pyfalog.error(f"Failed to refresh token for {char.characterName}: {e}")
                        if esi.tokenStatus(char) == EsiTokenStatus.NEEDS_LOGIN:
                            needLogin.append(char)

            except Exception as e:
                pyfalog.error(f"Error validating ESI tokens: {e}")
            finally:
                if self.announce and self.running:
                    Esi.tokenValidationFinished.emit(needLogin=needLogin)

    def stop(self):
        self.running = False


class Esi(EsiAccess, Singleton):
    # Emitted from whichever thread completed the action (the SSO callback server and token validation run in
    # their own threads): loggedIn(character=SsoCharacter), loggedOut(charID=int),
    # tokenStatusChanged(character=SsoCharacter, status=EsiTokenStatus),
    # tokenValidationFinished(needLogin=[SsoCharacter]) - after the startup check
    loggedIn = Signal('esi.loggedIn')
    loggedOut = Signal('esi.loggedOut')
    tokenStatusChanged = Signal('esi.tokenStatusChanged')
    tokenValidationFinished = Signal('esi.tokenValidationFinished')

    def __init__(self):
        self.settings = EsiSettings.getInstance()
        # {SsoCharacter ID: EsiTokenStatus}, learned from refresh attempts during this session
        self._tokenStatus = {}
        # {state: PKCE code verifier} of login pages opened and not completed yet. Several can be open at once
        # (e.g. browser tabs) and complete in any order
        self._pendingLogins = {}

        super().__init__()

        # these will be set when needed
        self.httpd = None
        self.state = None
        self.ssoTimer = None

        self.implicitCharacter = None

        # until I can get around to making proper caching and modifications to said cache, storee deleted fittings here
        # so that we can easily hide them in the fitting browser
        self.fittings_deleted = set()

    def delSsoCharacter(self, id):
        char = eos.db.getSsoCharacter(id, config.getClientSecret())

        # There is an issue in which the SSO character is not removed from any linked characters - a reference to the
        # sso character remains even though the SSO character is deleted which should have deleted the link. This is a
        # work around until we can figure out why. Manually delete SSOCharacter from all of it's characters
        for x in char.characters:
            x._Character__ssoCharacters.remove(char)
        eos.db.remove(char)
        self._tokenStatus.pop(id, None)
        Esi.loggedOut.emit(charID=id)

    def getSsoCharacters(self):
        chars = eos.db.getSsoCharacters(config.getClientSecret())
        return chars

    def getSsoCharacter(self, id, server=None):
        char = eos.db.getSsoCharacter(id, config.getClientSecret(), server)
        eos.db.commit()
        return char

    # ---- Token status ----

    def tokenStatus(self, ssoChar):
        status = self._tokenStatus.get(ssoChar.ID)
        if status is not None:
            return status
        return EsiTokenStatus.UNKNOWN if ssoChar.is_token_expired() else EsiTokenStatus.VALID

    def charactersNeedingLogin(self):
        return [char for char in self.getSsoCharacters() if self.tokenStatus(char) == EsiTokenStatus.NEEDS_LOGIN]

    def _setTokenStatus(self, ssoChar, status):
        if self._tokenStatus.get(ssoChar.ID) == status:
            return
        self._tokenStatus[ssoChar.ID] = status
        Esi.tokenStatusChanged.emit(character=ssoChar, status=status)

    def refresh(self, ssoChar):
        """Refresh access token (also used before every ESI request), recording whether the character is usable"""
        try:
            if ssoChar.refreshToken is None:
                raise GenericSsoError("No refresh token stored for {}".format(ssoChar.characterName))
            result = super().refresh(ssoChar)
        except Exception as e:
            loginRequired = isLoginRequiredError(e) or ssoChar.refreshToken is None
            self._setTokenStatus(ssoChar, EsiTokenStatus.NEEDS_LOGIN if loginRequired else EsiTokenStatus.ERROR)
            raise
        self._setTokenStatus(ssoChar, EsiTokenStatus.VALID)
        return result

    def getSkills(self, id):
        char = self.getSsoCharacter(id)
        resp = super().getSkills(char)
        return resp.json()

    def getSecStatus(self, id):
        char = self.getSsoCharacter(id)
        resp = super().getSecStatus(char)
        return resp.json()

    def getFittings(self, id):
        char = self.getSsoCharacter(id)
        resp = super().getFittings(char)
        return resp.json()

    def postFitting(self, id, json_str):
        # @todo: new fitting ID can be recovered from resp.data,
        char = self.getSsoCharacter(id)
        resp = super().postFitting(char, json_str)
        return resp

    def delFitting(self, id, fittingID):
        char = self.getSsoCharacter(id)
        super().delFitting(char, fittingID)
        self.fittings_deleted.add(fittingID)

    @property
    def startsLoginServer(self):
        """Whether login should use the local callback server (instead of the user pasting the result)"""
        return self.settings.get('loginMode') == EsiLoginMethod.SERVER and self.server_base.supports_auto_login

    def completeLogin(self, pastedText):
        """
        Finish a login from the text the user pasted after authenticating in the browser (the login dialog
        is in gui.ssoLogin). Raises GenericSsoError / APIException on failure.
        """
        pastedText = pastedText.strip()
        if self.server_name == "Serenity":
            s = re.search(r'(?<=code=)[a-zA-Z0-9\-_]*', pastedText)
            if s:
                # skip state verification and go directly through the auth code processing
                self.handleLogin(s.group(0))
            # todo: report pasted text without code
        else:
            self.handleServerRequest(json.loads(base64.b64decode(pastedText)))

    def stopServer(self):
        pyfalog.debug("Stopping Server")
        if self.httpd:
            self.httpd.stop()
            self.httpd = None

    def get_login_uri(self, redirect=None):
        uri = super().get_login_uri(redirect)
        self._pendingLogins[self.state] = self.code_verifier
        # Forget the oldest abandoned attempts
        while len(self._pendingLogins) > self.MAX_PENDING_LOGINS:
            self._pendingLogins.pop(next(iter(self._pendingLogins)))
        return uri

    MAX_PENDING_LOGINS = 20

    def startServer(self, port, keepRunning=False):  # todo: break this out into two functions: starting the server, and getting the URI
        """keepRunning: keep accepting logins after the first one (login sessions for several characters)"""
        pyfalog.debug("Starting server")

        # we need this to ensure that the previous get_request finishes, and then the socket will close
        if self.httpd:
            self.stopServer()
            time.sleep(1)

        self.httpd = StoppableHTTPServer(('localhost', port), AuthHandler)
        self.httpd.stopAfterLogin = not keepRunning
        port = self.httpd.socket.getsockname()[1]
        self.serverThread = threading.Thread(target=self.httpd.serve, args=(self.handleServerRequest,))
        self.serverThread.name = "SsoCallbackServer"
        self.serverThread.daemon = True
        self.serverThread.start()

        return 'http://localhost:{}'.format(port)

    def findSsoCharacter(self, characterID, name, server):
        """Character pyfa already has for an EVE login: by EVE character ID (survives renames), then by name"""
        for char in self.getSsoCharacters():
            if char.server == server and str(char.characterID) == str(characterID):
                return char
        return self.getSsoCharacter(name, server)

    def handleLogin(self, code, codeVerifier=None):
        """
        Complete a login with the authorization code. Whichever character was picked on the EVE login page is
        matched to the character pyfa already has (renewing its tokens), or added.
        """
        auth_response, data = self.auth(code, codeVerifier)

        sub_split = data["sub"].split(":")

        if len(sub_split) != 3:
            raise GenericSsoError("JWT sub does not contain the expected data. Contents: %s" % data["sub"])

        cid = sub_split[-1]
        currentCharacter = self.findSsoCharacter(cid, data['name'], self.server_base.name)
        if currentCharacter is None:
            currentCharacter = SsoCharacter(cid, data['name'], config.getClientSecret(), self.server_base.name)
        elif currentCharacter.characterName != data['name']:
            pyfalog.info("Character {} was renamed to {}", currentCharacter.characterName, data['name'])
            currentCharacter.characterName = data['name']

        Esi.update_token(currentCharacter, auth_response)

        eos.db.save(currentCharacter)
        # Logging in a character which already exists just renews its tokens
        self._setTokenStatus(currentCharacter, EsiTokenStatus.VALID)
        Esi.loggedIn.emit(character=currentCharacter)

    # get (endpoint, char, data?)

    def handleServerRequest(self, message):
        if not message:
            raise GenericSsoError("Could not parse out querystring parameters.")

        try:
            state_enc = message['state']
            state = json.loads(base64.b64decode(state_enc))['state']
        except Exception:
            raise GenericSsoError("There was a problem decoding state parameter.")

        # Any login page opened in this session may come back, in any order
        codeVerifier = self._pendingLogins.pop(state, None)
        if codeVerifier is None:
            pyfalog.warning("OAUTH state mismatch")
            raise GenericSsoError("OAUTH State Mismatch.")

        pyfalog.debug("Handling SSO login with: {0}", message)

        self.handleLogin(message['code'], codeVerifier)

    def startTokenValidation(self, announce=True):
        """
        Refresh expired tokens in the background, learning which characters need to log in again. With announce
        (startup), Esi.tokenValidationFinished tells the result; quiet checks only update token statuses.
        """
        expiredChars = []
        knownNeedLogin = []
        for char in self.getSsoCharacters():
            if self.tokenStatus(char) == EsiTokenStatus.NEEDS_LOGIN:
                knownNeedLogin.append(char)
            elif char.is_token_expired():
                expiredChars.append(char)
            else:
                pyfalog.debug(f"Token valid for {char.characterName}")

        if not expiredChars:
            if announce:
                Esi.tokenValidationFinished.emit(needLogin=knownNeedLogin)
            return

        pyfalog.debug("Starting ESI token validation thread")
        tokenValidationThread = EsiTokenValidationThread(expiredChars, announce=announce, knownNeedLogin=knownNeedLogin)
        tokenValidationThread.daemon = True
        tokenValidationThread.start()
