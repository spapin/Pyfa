"""
Notification primitives for code below the GUI layer.

- `Signal`: a service announces something (a fit was deleted, an SSO login finished) without knowing who
  listens; the GUI connects handlers. Handlers run on the emitting thread, so receivers which touch the UI
  must hand over to the main thread themselves (e.g. wx.PostEvent, which is thread-safe).
- `runOnMainThread(fn, ...)`: background workers deliver results through it. The GUI installs
  wx.CallAfter (see gui/__init__.py); without it (tests, scripts) the call happens immediately.
"""
from logbook import Logger

pyfalog = Logger(__name__)


class Signal:

    def __init__(self, name):
        self.name = name
        self._receivers = []

    def connect(self, receiver):
        if receiver not in self._receivers:
            self._receivers.append(receiver)

    def disconnect(self, receiver):
        if receiver in self._receivers:
            self._receivers.remove(receiver)

    def emit(self, *args, **kwargs):
        for receiver in list(self._receivers):
            try:
                receiver(*args, **kwargs)
            except (KeyboardInterrupt, SystemExit):
                raise
            except Exception as e:
                # One broken receiver must not keep the others from being notified
                pyfalog.error('Receiver {} of signal {} failed: {}', receiver, self.name, e)

    def __repr__(self):
        return '<Signal {} ({} receivers)>'.format(self.name, len(self._receivers))


_mainThreadDispatcher = None


def setMainThreadDispatcher(dispatcher):
    """Install function with wx.CallAfter signature: dispatcher(fn, *args, **kwargs)"""
    global _mainThreadDispatcher
    _mainThreadDispatcher = dispatcher


def runOnMainThread(fn, *args, **kwargs):
    if _mainThreadDispatcher is None:
        fn(*args, **kwargs)
    else:
        _mainThreadDispatcher(fn, *args, **kwargs)
