"""Bulk / automatic skill refresh of ESI characters (service/character.py), with ESI faked."""
import datetime
import time

import pytest

import config
import eos.db
from eos.saveddata.ssocharacter import SsoCharacter
from service.character import BulkSkillRefreshThread, Character
from service.const import EsiTokenStatus
from service.esi import Esi
from service.fit import Fit as FitService
from service.market import Market
from tests.support.fits import importFit


class FakeEsi:
    """Answers skill / security status requests per SSO character name"""

    def __init__(self, ssoByID):
        self.ssoByID = ssoByID
        self.skills = {}  # name -> skills response or exception
        self.status = {}  # name -> EsiTokenStatus
        self.requests = []

    def tokenStatus(self, ssoChar):
        return self.status.get(ssoChar.characterName, EsiTokenStatus.VALID)

    def getSkills(self, ssoID):
        name = self.ssoByID[ssoID]
        self.requests.append(name)
        outcome = self.skills[name]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    def getSecStatus(self, ssoID):
        return {'security_status': 2.5}


@pytest.fixture
def esiPilots():
    """Three pyfa characters linked to SSO characters, and a fake ESI answering for them"""
    sChar = Character.getInstance()
    clientHash = config.getClientSecret()
    stamp = str(time.time_ns())
    chars = []
    ssoByID = {}
    for index, name in enumerate(('Fresh', 'Revoked', 'Broken')):
        fullName = '{} {}'.format(name, stamp)
        sso = SsoCharacter(int(stamp[-7:]) * 10 + index, fullName, clientHash, 'Tranquility', 'access',
                           config.cipher.encrypt(b'refresh'))
        sso.accessTokenExpires = datetime.datetime.now() + datetime.timedelta(minutes=20)
        eos.db.save(sso)
        char = sChar.getCharacter(sChar.new(fullName).ID)
        char.setSsoCharacter(sso, clientHash)
        eos.db.commit()
        ssoByID[sso.ID] = fullName
        chars.append(char)
    fake = FakeEsi(ssoByID)
    with Esi.override(fake):
        yield chars, fake


def gunneryID():
    return Market.getInstance().getItem('Gunnery').ID


def test_bulk_refresh_updates_skills_and_reports_each_character(esiPilots):
    (fresh, revoked, broken), fake = esiPilots
    fake.skills[fresh.name] = {'skills': [{'skill_id': gunneryID(), 'trained_skill_level': 3}]}
    fake.status[revoked.name] = EsiTokenStatus.NEEDS_LOGIN
    fake.skills[broken.name] = RuntimeError('ESI is down')
    announced = []
    receiver = lambda results: announced.append(results)  # noqa: E731
    Character.skillsRefreshed.connect(receiver)
    done = []
    try:
        # runOnMainThread calls directly when no GUI is installed: run synchronously
        BulkSkillRefreshThread([fresh.ID, revoked.ID, broken.ID], callback=done.append).run()
    finally:
        Character.skillsRefreshed.disconnect(receiver)
    statuses = {r.name: r.status for r in done[0]}
    assert statuses == {fresh.name: 'ok', revoked.name: 'needsLogin', broken.name: 'error'}
    assert revoked.name not in fake.requests, 'characters needing login are not even tried'
    assert fresh.getSkill(gunneryID()).level == 3
    assert fresh.secStatus == pytest.approx(2.5)
    assert announced == [done[0]]
    sChar = Character.getInstance()
    assert sChar.lastSkillFetch(fresh.ID) is not None
    assert sChar.lastSkillFetch(broken.ID) is None


def test_stale_characters_by_fetch_age(esiPilots):
    (fresh, revoked, broken), fake = esiPilots
    sChar = Character.getInstance()
    sChar.recordSkillFetch(fresh.ID)
    sChar._skillFetchTimes()[str(broken.ID)] = time.time() - 30 * 3600
    stale = {c.ID for c in sChar.staleEsiCharacters(maxAgeHours=24)}
    assert fresh.ID not in stale
    assert broken.ID in stale and revoked.ID in stale  # 30h old, never fetched
    assert {c.ID for c in sChar.staleEsiCharacters(maxAgeHours=48)} >= {revoked.ID}
    assert broken.ID not in {c.ID for c in sChar.staleEsiCharacters(maxAgeHours=48)}


def test_fits_flown_by_refreshed_characters_are_recalculated(esiPilots):
    (fresh, revoked, broken), fake = esiPilots
    sFit = FitService.getInstance()
    rifter = importFit('rifter')
    fake.skills[fresh.name] = {'skills': [{'skill_id': gunneryID(), 'trained_skill_level': 5}]}
    BulkSkillRefreshThread([fresh.ID]).run()
    sFit.changeChar(rifter.ID, fresh.ID)
    dpsBefore = rifter.getWeaponDps().total
    # Next refresh: ESI says Gunnery is only at 1 now (e.g. another character linked)
    fake.skills[fresh.name] = {'skills': [{'skill_id': gunneryID(), 'trained_skill_level': 1}]}
    BulkSkillRefreshThread([fresh.ID]).run()
    assert sFit.recalcFitsWithCharacters({fresh.ID}) == {rifter.ID}
    assert rifter.getWeaponDps().total < dpsBefore
    assert sFit.recalcFitsWithCharacters({broken.ID}) == set()
