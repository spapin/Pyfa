"""Import / export code (service/port) uses fit operations directly, without the GUI."""
import json

from service.const import PortEftOptions
from service.fitOps.calc.module.localRemove import CalcRemoveLocalModulesCommand
from tests.fitops.test_fit_operations import refresh
from service.port import Port
from service.port.efs import EfsPort
from tests.support.fits import importFit


def fitted(fit):
    return [(m.item.name, m.chargeID) for m in fit.modules if not m.isEmpty]


def test_efs_export_probes_mwd_speed_and_restores_fit():
    # With ship type data, EFS export temporarily fits a T2 MWD through fit operations to measure speed
    drake = importFit('drake')
    pos = next(i for i, m in enumerate(drake.modules) if not m.isEmpty and m.item.name == 'Warp Disruptor II')
    assert CalcRemoveLocalModulesCommand(drake.ID, [pos]).Do()  # free a mid slot for the MWD
    refresh(drake)
    before = fitted(drake)
    data = json.loads(EfsPort.exportEfs(drake, 1, None))
    assert data['name'] == drake.name
    assert data['typeID'] == drake.ship.item.ID
    assert data['weaponDPS'] > 0
    assert data['mwdPropSpeed'] > data['unpropedSpeed']
    assert fitted(drake) == before


def test_efs_export_without_free_mid_slot():
    # Used to crash with IndexError when the probe MWD could not be fit
    drake = importFit('drake')
    before = fitted(drake)
    data = json.loads(EfsPort.exportEfs(drake, 1, None))
    assert data['mwdPropSpeed'] is None
    assert fitted(drake) == before


def test_eft_round_trip():
    rifter = importFit('rifter')
    options = {option: True for option in PortEftOptions}
    text = Port.exportEft(rifter, options)
    _, fits = Port.importFitFromBuffer(text)
    assert sorted(fitted(fits[0])) == sorted(fitted(rifter))
