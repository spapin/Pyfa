"""
Per-fit undo / redo history of GUI commands (Ctrl+Z / Ctrl+Y act on the active fit's). Moved here from the
fit service, which only announces deleted fits (plans/layering-cleanup.md phase 4).
"""
# noinspection PyPackageRequirements
import wx

from service.fit import Fit

_processors = {}


def getCommandProcessor(fitID):
    processor = _processors.get(fitID)
    if processor is None:
        processor = _processors[fitID] = wx.CommandProcessor(maxCommands=100)
    return processor


def _forgetFit(fitID):
    _processors.pop(fitID, None)


Fit.fitDeleted.connect(_forgetFit)
