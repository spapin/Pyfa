"""Notification primitives that let services talk to the GUI without importing it (utils/events.py)."""
from service.fit import Fit as FitService
from tests.support.fits import importFit
from utils import events
from utils.events import Signal, runOnMainThread


def test_signal_delivers_to_connected_receivers():
    signal = Signal('test')
    got = []
    receiver = lambda value: got.append(value)  # noqa: E731
    signal.connect(receiver)
    signal.connect(receiver)  # connecting twice delivers once
    signal.emit(1)
    signal.disconnect(receiver)
    signal.emit(2)
    assert got == [1]


def test_broken_receiver_does_not_block_others():
    signal = Signal('test')
    got = []

    def broken(value):
        raise RuntimeError('boom')

    signal.connect(broken)
    signal.connect(lambda value: got.append(value))
    signal.emit('x')
    assert got == ['x']


def test_run_on_main_thread_uses_installed_dispatcher():
    calls = []
    previous = events._mainThreadDispatcher
    try:
        events.setMainThreadDispatcher(None)
        runOnMainThread(calls.append, 'direct')
        events.setMainThreadDispatcher(lambda fn, *args: calls.append(('dispatched', args)))
        runOnMainThread(calls.append, 'queued')
    finally:
        events.setMainThreadDispatcher(previous)
    assert calls == ['direct', ('dispatched', ('queued',))]


def test_fit_service_announces_deleted_fits():
    sFit = FitService.getInstance()
    fitID = importFit('bellicose').ID
    sFit.commit()
    deleted = []
    FitService.fitDeleted.connect(deleted.append)
    try:
        sFit.deleteFit(fitID)
    finally:
        FitService.fitDeleted.disconnect(deleted.append)
    assert deleted == [fitID]
