"""
Golden-value tests: calculated stats of reference fits must not change during refactoring.

Regenerate snapshots (only when a change of numbers is intended, e.g. after a gamedata update):
    uv run pytest tests/engine --update-golden
"""
import json
import math
import os

import pytest

import eos.db
from service.fit import Fit as FitService
from tests.support.fits import importFit

GOLDEN_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'golden_stats.json')


def _num(value):
    if value is None:
        return None
    value = float(value)
    if math.isinf(value) or math.isnan(value):
        return str(value)
    return round(value, 6)


def fitStats(fit):
    return {
        'hp': {k: _num(v) for k, v in fit.hp.items()},
        'ehp': {k: _num(v) for k, v in fit.ehp.items()},
        'weaponDps': _num(fit.getWeaponDps().total),
        'weaponVolley': _num(fit.getWeaponVolley().total),
        'droneDps': _num(fit.getDroneDps().total),
        'totalDps': _num(fit.getTotalDps().total),
        'capStable': bool(fit.capStable),
        'capState': _num(fit.capState),
        'capUsed': _num(fit.capUsed),
        'capRecharge': _num(fit.capRecharge),
        'maxSpeed': _num(fit.maxSpeed),
        'alignTime': _num(fit.alignTime),
        'signatureRadius': _num(fit.ship.getModifiedItemAttr('signatureRadius')),
        'maxTargetRange': _num(fit.maxTargetRange),
        'maxTargets': _num(fit.maxTargets),
        'scanStrength': _num(fit.scanStrength),
        'cpuUsed': _num(fit.cpuUsed),
        'pgUsed': _num(fit.pgUsed),
        'calibrationUsed': _num(fit.calibrationUsed),
        'remoteReps': [_num(v) for v in fit.getRemoteReps()],
    }


def _withProjection(targetKey, sourceKey):
    from gui.fitCommands.calc.projectedFit.add import CalcAddProjectedFitCommand
    target = importFit(targetKey)
    source = importFit(sourceKey)
    assert CalcAddProjectedFitCommand(fitID=target.ID, projectedFitID=source.ID, amount=1).Do()
    return target


def _withCommand(targetKey, boosterKey):
    from gui.fitCommands.calc.commandFit.add import CalcAddCommandCommand
    target = importFit(targetKey)
    booster = importFit(boosterKey)
    assert CalcAddCommandCommand(fitID=target.ID, commandFitID=booster.ID).Do()
    return target


SCENARIOS = {
    'rifter': lambda: importFit('rifter'),
    'drake': lambda: importFit('drake'),
    'vexor': lambda: importFit('vexor'),
    'naglfar': lambda: importFit('naglfar'),
    'astrahus': lambda: importFit('astrahus'),
    'proteus': lambda: importFit('proteus'),
    'guardian': lambda: importFit('guardian'),
    'drake_projected_painters_webs': lambda: _withProjection('drake', 'bellicose'),
    'drake_shield_command_bursts': lambda: _withCommand('drake', 'claymore'),
}


def _load():
    if not os.path.isfile(GOLDEN_PATH):
        return {}
    with open(GOLDEN_PATH, encoding='utf-8') as f:
        return json.load(f)


def _assertMatches(actual, expected, path):
    if isinstance(expected, dict):
        assert isinstance(actual, dict) and actual.keys() == expected.keys(), path
        for k in expected:
            _assertMatches(actual[k], expected[k], '{}.{}'.format(path, k))
    elif isinstance(expected, list):
        assert isinstance(actual, list) and len(actual) == len(expected), path
        for i, (a, e) in enumerate(zip(actual, expected)):
            _assertMatches(a, e, '{}[{}]'.format(path, i))
    elif isinstance(expected, float) and not isinstance(expected, bool):
        assert actual == pytest.approx(expected, rel=1e-6, abs=1e-6), '{}: {} != {}'.format(path, actual, expected)
    else:
        assert actual == expected, '{}: {} != {}'.format(path, actual, expected)


@pytest.mark.parametrize('scenario', sorted(SCENARIOS))
def test_golden_stats(scenario, updateGolden):
    fit = SCENARIOS[scenario]()
    eos.db.commit()
    sFit = FitService.getInstance()
    sFit.recalc(fit)
    sFit.fill(fit)
    actual = fitStats(fit)
    golden = _load()
    if updateGolden:
        golden[scenario] = actual
        with open(GOLDEN_PATH, 'w', encoding='utf-8') as f:
            json.dump(golden, f, indent=2, sort_keys=True)
            f.write('\n')
        return
    assert scenario in golden, 'no snapshot for {}, run with --update-golden'.format(scenario)
    _assertMatches(actual, golden[scenario], scenario)
