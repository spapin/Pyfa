"""
Fit operations (service/fitOps, moved out of gui/fitCommands in plans/layering-cleanup.md phase 2):
each operation must change the fit as intended and Undo must restore it exactly, stats included.
"""
import pytest

import eos.db
from eos.const import FittingModuleState
from service.fitOps.calc.booster.add import CalcAddBoosterCommand
from service.fitOps.calc.commandFit.add import CalcAddCommandCommand
from service.fitOps.calc.drone.localAdd import CalcAddLocalDroneCommand
from service.fitOps.calc.drone.localRemove import CalcRemoveLocalDroneCommand
from service.fitOps.calc.implant.add import CalcAddImplantCommand
from service.fitOps.calc.module.changeCharges import CalcChangeModuleChargesCommand
from service.fitOps.calc.module.localAdd import CalcAddLocalModuleCommand
from service.fitOps.calc.module.localChangeStates import CalcChangeLocalModuleStatesCommand
from service.fitOps.calc.module.localRemove import CalcRemoveLocalModulesCommand
from service.fitOps.calc.module.localReplace import CalcReplaceLocalModuleCommand
from service.fitOps.calc.module.localSwap import CalcSwapLocalModuleCommand
from service.fitOps.calc.module.projectedAdd import CalcAddProjectedModuleCommand
from service.fitOps.calc.projectedFit.add import CalcAddProjectedFitCommand
from service.fitOps import BoosterInfo, DroneInfo, ImplantInfo, InternalCommandHistory, ModuleInfo
from service.fit import Fit as FitService
from service.market import Market
from tests.engine.test_golden_stats import fitStats
from tests.support.fits import importFit


def itemID(name):
    return Market.getInstance().getItem(name).ID


def snapshot(fit):
    """
    Everything an operation might touch, in comparable form. Placement of empty slot placeholders is
    not compared: calc commands don't restore it (GUI commands do, via restoreRemovedDummies), only
    their amount per slot type is.
    """
    def mods(lst):
        fitted = [(m.itemID, m.chargeID, m.state) for m in lst if not m.isEmpty]
        empties = sorted(int(m.slot) for m in lst if m.isEmpty)
        return fitted, empties
    return {
        'modules': mods(fit.modules),
        'projectedModules': mods(fit.projectedModules),
        'drones': [(d.itemID, d.amount, d.amountActive) for d in fit.drones],
        'implants': sorted((i.itemID, i.active) for i in fit.implants),
        'boosters': sorted((b.itemID, b.active) for b in fit.boosters),
        'projectedFits': sorted(f.ID for f in fit.projectedFits),
        'commandFits': sorted(f.ID for f in fit.commandFits),
    }


def refresh(fit):
    eos.db.flush()
    sFit = FitService.getInstance()
    sFit.recalc(fit)
    sFit.fill(fit)
    eos.db.commit()
    return fitStats(fit)


def position(fit, name):
    return next(i for i, m in enumerate(fit.modules) if not m.isEmpty and m.item.name == name)


def emptyPosition(fit, slot):
    return next(i for i, m in enumerate(fit.modules) if m.isEmpty and m.slot == slot)


def roundTrip(fit, command, check):
    """Do command, run check on the changed fit, Undo, and require the original fit (and stats) back"""
    beforeStats = refresh(fit)
    before = snapshot(fit)
    assert command.Do()
    refresh(fit)
    check(fit)
    assert snapshot(fit) != before, 'operation changed nothing'
    assert command.Undo()
    afterStats = refresh(fit)
    assert snapshot(fit) == before
    assert afterStats == beforeStats


@pytest.fixture
def rifter():
    return importFit('rifter')


def test_add_local_module(rifter):
    sar = itemID('Small Armor Repairer I')
    # Rifter lows are full; drop one first so there is a free slot
    pos = position(rifter, 'Small Armor Repairer II')
    assert CalcRemoveLocalModulesCommand(rifter.ID, [pos]).Do()
    refresh(rifter)
    roundTrip(
        rifter, CalcAddLocalModuleCommand(rifter.ID, ModuleInfo(itemID=sar)),
        lambda fit: any(not m.isEmpty and m.itemID == sar for m in fit.modules))


def test_remove_local_module_restores_charge_and_state(rifter):
    pos = position(rifter, '200mm AutoCannon II')
    roundTrip(
        rifter, CalcRemoveLocalModulesCommand(rifter.ID, [pos]),
        lambda fit: fit.modules[pos].isEmpty)


def test_replace_local_module(rifter):
    pos = position(rifter, 'Small Armor Repairer II')
    newID = itemID('Small Armor Repairer I')
    roundTrip(
        rifter, CalcReplaceLocalModuleCommand(rifter.ID, pos, ModuleInfo(itemID=newID)),
        lambda fit: fit.modules[pos].itemID == newID)


def test_swap_local_modules(rifter):
    p1 = position(rifter, 'Damage Control II')
    p2 = position(rifter, 'Gyrostabilizer II')
    roundTrip(
        rifter, CalcSwapLocalModuleCommand(rifter.ID, p1, p2),
        lambda fit: fit.modules[p1].item.name == 'Gyrostabilizer II')


def test_change_charges(rifter):
    pos = position(rifter, '200mm AutoCannon II')
    newCharge = itemID('Republic Fleet Phased Plasma S')
    roundTrip(
        rifter, CalcChangeModuleChargesCommand(rifter.ID, projected=False, chargeMap={pos: newCharge}),
        lambda fit: fit.modules[pos].chargeID == newCharge)


def test_change_module_states(rifter):
    pos = position(rifter, '1MN Afterburner II')
    roundTrip(
        rifter, CalcChangeLocalModuleStatesCommand(rifter.ID, mainPosition=pos, positions=[pos], click='right'),
        lambda fit: fit.modules[pos].state == FittingModuleState.OFFLINE)


def test_add_and_remove_drones():
    vexor = importFit('vexor')
    hobgoblin = itemID('Hobgoblin II')
    roundTrip(
        vexor, CalcAddLocalDroneCommand(vexor.ID, DroneInfo(amount=3, amountActive=0, itemID=hobgoblin)),
        lambda fit: any(d.itemID == hobgoblin and d.amount == 3 for d in fit.drones))
    hammerheadPos = next(i for i, d in enumerate(vexor.drones) if d.item.name == 'Hammerhead II')
    roundTrip(
        vexor, CalcRemoveLocalDroneCommand(vexor.ID, hammerheadPos, amount=2),
        lambda fit: fit.drones[hammerheadPos].amount == 3)


def test_implant_replaces_same_slot(rifter):
    first = itemID("Zainou 'Gypsy' CPU Management EE-601")
    second = itemID("Zainou 'Gypsy' CPU Management EE-603")
    assert CalcAddImplantCommand(rifter.ID, ImplantInfo(itemID=first)).Do()
    refresh(rifter)
    roundTrip(
        rifter, CalcAddImplantCommand(rifter.ID, ImplantInfo(itemID=second)),
        lambda fit: [i.itemID for i in fit.implants] == [second])


def test_booster_replaces_same_slot(rifter):
    first = itemID('Standard Blue Pill Booster')
    second = itemID('Improved Blue Pill Booster')
    assert CalcAddBoosterCommand(rifter.ID, BoosterInfo(itemID=first)).Do()
    refresh(rifter)
    roundTrip(
        rifter, CalcAddBoosterCommand(rifter.ID, BoosterInfo(itemID=second)),
        lambda fit: [b.itemID for b in fit.boosters] == [second])


def test_system_effect_replaces_previous_one(rifter):
    first = itemID('Class 1 Wolf Rayet Effects')
    second = itemID('Class 2 Wolf Rayet Effects')
    assert CalcAddProjectedModuleCommand(rifter.ID, ModuleInfo(itemID=first)).Do()
    refresh(rifter)
    roundTrip(
        rifter, CalcAddProjectedModuleCommand(rifter.ID, ModuleInfo(itemID=second)),
        lambda fit: [m.itemID for m in fit.projectedModules] == [second])


def test_projected_fit(rifter):
    bellicose = importFit('bellicose')
    roundTrip(
        rifter, CalcAddProjectedFitCommand(rifter.ID, bellicose.ID, amount=2),
        lambda fit: [f.ID for f in fit.projectedFits] == [bellicose.ID])


def test_command_fit():
    drake = importFit('drake')
    claymore = importFit('claymore')
    roundTrip(
        drake, CalcAddCommandCommand(drake.ID, claymore.ID),
        lambda fit: [f.ID for f in fit.commandFits] == [claymore.ID])


def test_subsystem_add_replaces_same_subsystem_slot():
    proteus = importFit('proteus')
    newSub = itemID('Proteus Propulsion - Interdiction Nullifier')
    roundTrip(
        proteus, CalcAddLocalModuleCommand(proteus.ID, ModuleInfo(itemID=newSub)),
        lambda fit: any(not m.isEmpty and m.itemID == newSub for m in fit.modules))


def test_history_batch_rolls_back_on_failure(rifter):
    """InternalCommandHistory.submitBatch undoes already submitted commands when one fails"""
    before = snapshot(rifter)
    pos = position(rifter, 'Damage Control II')
    history = InternalCommandHistory()
    ok = history.submitBatch(
        CalcRemoveLocalModulesCommand(rifter.ID, [pos]),
        # Rifter has no free high slot for a fourth turret: this one fails
        CalcAddLocalModuleCommand(rifter.ID, ModuleInfo(itemID=itemID('200mm AutoCannon II'))))
    assert not ok
    refresh(rifter)
    assert snapshot(rifter) == before


def test_history_undo_all(rifter):
    before = snapshot(rifter)
    history = InternalCommandHistory()
    assert history.submit(CalcRemoveLocalModulesCommand(rifter.ID, [position(rifter, 'Damage Control II')]))
    assert history.submit(CalcRemoveLocalModulesCommand(rifter.ID, [position(rifter, 'Gyrostabilizer II')]))
    assert len(history) == 2
    assert history.undoAll()
    assert len(history) == 0
    refresh(rifter)
    assert snapshot(rifter) == before


def test_commit_changes_is_the_unit_of_work(rifter):
    """Fit.commitChanges(): flush + recalc + refill placeholders + commit, as GUI commands use it"""
    sFit = FitService.getInstance()
    refresh(rifter)
    ehpBefore = sum(rifter.ehp.values())
    pos = position(rifter, 'Damage Control II')
    cmd = CalcRemoveLocalModulesCommand(rifter.ID, [pos], recalc=False)
    assert cmd.Do()
    sFit.commitChanges(rifter.ID)
    assert sum(rifter.ehp.values()) < ehpBefore, 'stats recalculated'
    assert not eos.db.saveddata_session.dirty and not eos.db.saveddata_session.new, 'everything committed'
    cmd.Undo()
    sFit.commitChanges(rifter.ID)
    assert sum(rifter.ehp.values()) == pytest.approx(ehpBefore)
