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
