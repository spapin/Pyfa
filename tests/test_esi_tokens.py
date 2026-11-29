"""SSO token status tracking: which characters need to log in again (service/esi.py), without network."""
import datetime

import pytest
from cryptography.fernet import InvalidToken

import service.esi as esiModule
from service.const import EsiTokenStatus
from service.esi import Esi, EsiTokenValidationThread, isLoginRequiredError
from service.esiAccess import APIException, EsiAccess


class FakeSsoChar:
    def __init__(self, ID, name, expired=True, refreshToken=b'encrypted'):
        self.ID = ID
        self.characterName = name
        self.refreshToken = refreshToken
        self.accessTokenExpires = (
            datetime.datetime.now() - datetime.timedelta(minutes=5) if expired
            else datetime.datetime.now() + datetime.timedelta(minutes=5))

    def is_token_expired(self):
        return datetime.datetime.now() >= self.accessTokenExpires


@pytest.fixture
def esi(monkeypatch):
    """Esi service without its network setup (SSO metadata), refreshes faked per character name"""
    instance = Esi.__new__(Esi)
    instance._tokenStatus = {}
    outcomes = {}

    def fakeRefresh(self, ssoChar):
        outcome = outcomes[ssoChar.characterName]
        if isinstance(outcome, Exception):
            raise outcome
        ssoChar.accessTokenExpires = datetime.datetime.now() + datetime.timedelta(minutes=20)
        return {'access_token': 'x'}

    monkeypatch.setattr(EsiAccess, 'refresh', fakeRefresh)
    monkeypatch.setattr(esiModule.eos.db, 'save', lambda obj: None)
    instance.outcomes = outcomes
    with Esi.override(instance):
        yield instance


def apiError(status, error):
    return APIException('https://login.eveonline.com/v2/oauth/token', status, {'error': error})


@pytest.mark.parametrize('error, loginRequired', [
    (apiError(400, 'invalid_grant'), True),
    (apiError(401, 'invalid_token'), True),
    (apiError(403, 'Token is not valid for scope'), True),
    (InvalidToken(), True),
    (apiError(502, 'Timeout contacting tranquility'), False),
    (apiError(500, 'internal server error'), False),
    (ConnectionError('offline'), False),
])
def test_classifies_refresh_failures(error, loginRequired):
    assert isLoginRequiredError(error) is loginRequired


def test_status_defaults_from_token_expiry(esi):
    assert esi.tokenStatus(FakeSsoChar(1, 'Fresh', expired=False)) == EsiTokenStatus.VALID
    assert esi.tokenStatus(FakeSsoChar(2, 'Stale', expired=True)) == EsiTokenStatus.UNKNOWN


def test_refresh_records_status_and_announces_changes(esi):
    good, revoked, offline = FakeSsoChar(1, 'Good'), FakeSsoChar(2, 'Revoked'), FakeSsoChar(3, 'Offline')
    esi.outcomes.update({'Good': None, 'Revoked': apiError(400, 'invalid_grant'), 'Offline': ConnectionError()})
    changes = []
    receiver = lambda character, status: changes.append((character.characterName, status))  # noqa: E731
    Esi.tokenStatusChanged.connect(receiver)
    try:
        esi.refresh(good)
        for char in (revoked, offline):
            with pytest.raises(Exception):
                esi.refresh(char)
        esi.refresh(good)  # unchanged status: no second announcement
    finally:
        Esi.tokenStatusChanged.disconnect(receiver)
    assert esi.tokenStatus(good) == EsiTokenStatus.VALID
    assert esi.tokenStatus(revoked) == EsiTokenStatus.NEEDS_LOGIN
    assert esi.tokenStatus(offline) == EsiTokenStatus.ERROR
    assert changes == [('Good', EsiTokenStatus.VALID), ('Revoked', EsiTokenStatus.NEEDS_LOGIN),
                       ('Offline', EsiTokenStatus.ERROR)]


def test_missing_refresh_token_needs_login(esi):
    char = FakeSsoChar(1, 'Empty', refreshToken=None)
    with pytest.raises(Exception):
        esi.refresh(char)
    assert esi.tokenStatus(char) == EsiTokenStatus.NEEDS_LOGIN


def test_startup_validation_announces_characters_needing_login(esi):
    chars = [FakeSsoChar(1, 'Good'), FakeSsoChar(2, 'Revoked'), FakeSsoChar(3, 'Offline')]
    esi.outcomes.update({'Good': None, 'Revoked': apiError(400, 'invalid_grant'), 'Offline': ConnectionError()})
    announced = []
    receiver = lambda needLogin: announced.append([c.characterName for c in needLogin])  # noqa: E731
    Esi.tokenValidationFinished.connect(receiver)
    try:
        EsiTokenValidationThread(chars, announce=True).run()  # synchronously
        EsiTokenValidationThread(chars, announce=False).run()  # quiet check: no announcement
    finally:
        Esi.tokenValidationFinished.disconnect(receiver)
    assert announced == [['Revoked']]


def test_needing_login_list(esi, monkeypatch):
    chars = [FakeSsoChar(1, 'Good', expired=False), FakeSsoChar(2, 'Revoked')]
    monkeypatch.setattr(Esi, 'getSsoCharacters', lambda self: chars)
    esi.outcomes['Revoked'] = apiError(400, 'invalid_grant')
    with pytest.raises(APIException):
        esi.refresh(chars[1])
    assert [c.characterName for c in esi.charactersNeedingLogin()] == ['Revoked']


def test_startup_announcement_includes_characters_already_known_to_need_login(esi, monkeypatch):
    known = FakeSsoChar(1, 'Known')
    fresh = FakeSsoChar(2, 'Fresh')
    chars = [known, fresh]
    monkeypatch.setattr(Esi, 'getSsoCharacters', lambda self: chars)
    esi.outcomes.update({'Known': apiError(400, 'invalid_grant'), 'Fresh': None})
    with pytest.raises(APIException):
        esi.refresh(known)
    announced = []
    receiver = lambda needLogin: announced.append([c.characterName for c in needLogin])  # noqa: E731
    Esi.tokenValidationFinished.connect(receiver)
    started = []
    monkeypatch.setattr(EsiTokenValidationThread, 'start', lambda self: started.append(self) or self.run())
    try:
        esi.startTokenValidation(announce=True)
    finally:
        Esi.tokenValidationFinished.disconnect(receiver)
    assert [c.characterName for c in started[0].chars] == ['Fresh'], 'known failures are not retried'
    assert announced == [['Known']]


# ---- Logging in several characters, in any order ----

import base64  # noqa: E402
import json  # noqa: E402
from urllib.parse import parse_qs, urlparse  # noqa: E402

import config  # noqa: E402
import eos.db  # noqa: E402
from eos.saveddata.ssocharacter import SsoCharacter  # noqa: E402


@pytest.fixture
def loginEsi(monkeypatch):
    """Esi able to build login pages and complete logins without network: auth() is faked per code"""
    instance = Esi.__new__(Esi)
    instance._tokenStatus = {}
    instance._pendingLogins = {}
    instance.settings = type('S', (), {'get': staticmethod(lambda key: 0)})()
    instance.server_base = config.supported_servers['Tranquility']
    instance.server_name = instance.server_base.name
    instance.server_meta = {'authorization_endpoint': 'https://login.example/authorize', 'token_endpoint': 'x'}
    instance.state = None
    logins = {}  # code -> (character ID, name)
    verifiersUsed = []

    def fakeAuth(code, codeVerifier=None):
        verifiersUsed.append((code, codeVerifier))
        cid, name = logins[code]
        tokens = {'access_token': 'access-' + code, 'expires_in': 1200, 'refresh_token': 'refresh-' + code}
        return tokens, {'name': name, 'sub': 'CHARACTER:EVE:{}'.format(cid)}

    instance.auth = fakeAuth
    instance.logins = logins
    instance.verifiersUsed = verifiersUsed
    with Esi.override(instance):
        yield instance


def stateOf(uri):
    """What the login page hands back for a login started with this URI"""
    return parse_qs(urlparse(uri).query)['state'][0]


def test_open_login_pages_complete_in_any_order(loginEsi):
    uris = [loginEsi.get_login_uri('http://localhost:1') for _ in range(3)]
    verifiers = list(loginEsi._pendingLogins.values())
    loginEsi.logins.update({'c1': (95000011, 'Pilot A'), 'c2': (95000012, 'Pilot B'), 'c3': (95000013, 'Pilot C')})
    # The third page is used first, then the first, then the second
    for uri, code in ((uris[2], 'c3'), (uris[0], 'c1'), (uris[1], 'c2')):
        loginEsi.handleServerRequest({'state': stateOf(uri), 'code': code})
    assert loginEsi.verifiersUsed == [('c3', verifiers[2]), ('c1', verifiers[0]), ('c2', verifiers[1])]
    names = sorted(c.characterName for c in loginEsi.getSsoCharacters() if c.characterName.startswith('Pilot '))
    assert names == ['Pilot A', 'Pilot B', 'Pilot C']
    # A login page can't be used twice, and unknown ones are refused
    with pytest.raises(esiModule.GenericSsoError):
        loginEsi.handleServerRequest({'state': stateOf(uris[0]), 'code': 'c1'})
    with pytest.raises(esiModule.GenericSsoError):
        bogus = base64.b64encode(json.dumps({'state': 'nope'}).encode()).decode()
        loginEsi.handleServerRequest({'state': bogus, 'code': 'c1'})


def test_login_renews_existing_character_matched_by_id(loginEsi):
    existing = SsoCharacter(95000021, 'Old Name', config.getClientSecret(), 'Tranquility', 'old-access',
                            config.cipher.encrypt(b'old-refresh'))
    existing.accessTokenExpires = datetime.datetime.now() - datetime.timedelta(days=30)
    eos.db.save(existing)
    loginEsi._setTokenStatus(existing, EsiTokenStatus.NEEDS_LOGIN)
    countBefore = len(loginEsi.getSsoCharacters())
    loginEsi.logins['r1'] = (95000021, 'New Name')  # renamed in game
    loginEsi.handleServerRequest({'state': stateOf(loginEsi.get_login_uri('http://localhost:1')), 'code': 'r1'})
    assert len(loginEsi.getSsoCharacters()) == countBefore, 'matched, not added'
    assert existing.characterName == 'New Name'
    assert existing.accessToken == 'access-r1'
    assert config.cipher.decrypt(existing.refreshToken) == b'refresh-r1'
    assert loginEsi.tokenStatus(existing) == EsiTokenStatus.VALID
