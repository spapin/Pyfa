import wx

import gui.mainFrame
from gui import globalEvents as GE
from service.fitOps.calc.module.localAdd import CalcAddLocalModuleCommand
from service.fitOps import InternalCommandHistory, ModuleInfo, restoreRemovedDummies
from service.fit import Fit
from service.market import Market


class GuiFillWithNewLocalModulesCommand(wx.Command):

    def __init__(self, fitID, itemID):
        wx.Command.__init__(self, True, 'Fill with New Local Modules')
        self.internalHistory = InternalCommandHistory()
        self.fitID = fitID
        self.itemID = itemID
        self.savedRemovedDummies = None

    def Do(self):
        info = ModuleInfo(itemID=self.itemID)
        added_modules = 0
        while True:
            cmd = CalcAddLocalModuleCommand(fitID=self.fitID, newModInfo=info)
            if not self.internalHistory.submit(cmd):
                break
            added_modules += 1
        Market.getInstance().storeRecentlyUsed(self.itemID)
        sFit = Fit.getInstance()
        # Only last command decides if we need to recalc here or not
        self.savedRemovedDummies = sFit.commitChanges(self.fitID, recalc=cmd.needsGuiRecalc)
        success = added_modules > 0
        wx.PostEvent(
            gui.mainFrame.MainFrame.getInstance(),
            GE.FitChanged(fitIDs=(self.fitID,), action='modadd', typeID=self.itemID)
            if success else
            GE.FitChanged(fitIDs=(self.fitID,)))
        return success

    def Undo(self):
        sFit = Fit.getInstance()
        fit = sFit.getFit(self.fitID)
        restoreRemovedDummies(fit, self.savedRemovedDummies)
        success = self.internalHistory.undoAll()
        sFit.commitChanges(self.fitID)
        wx.PostEvent(
            gui.mainFrame.MainFrame.getInstance(),
            GE.FitChanged(fitIDs=(self.fitID,), action='moddel', typeID=self.itemID)
            if success else
            GE.FitChanged(fitIDs=(self.fitID,)))
        return success
