import wx

import gui.mainFrame
from gui import globalEvents as GE
from service.fitOps.calc.module.localRemove import CalcRemoveLocalModulesCommand
from service.fitOps import InternalCommandHistory, restoreRemovedDummies
from service.fit import Fit
from service.market import Market


class GuiRemoveLocalModuleCommand(wx.Command):

    def __init__(self, fitID, positions):
        wx.Command.__init__(self, True, 'Remove Local Module')
        self.internalHistory = InternalCommandHistory()
        self.fitID = fitID
        self.positions = positions
        self.savedTypeIDs = None
        self.savedRemovedDummies = None

    def Do(self):
        sMkt = Market.getInstance()
        sFit = Fit.getInstance()
        fit = sFit.getFit(self.fitID)
        self.savedTypeIDs = {m.itemID for m in fit.modules if not m.isEmpty}
        cmd = CalcRemoveLocalModulesCommand(fitID=self.fitID, positions=self.positions)
        success = self.internalHistory.submit(cmd)
        for container in (cmd.savedSubInfos, cmd.savedModInfos):
            for position in sorted(container, reverse=True):
                modInfo = container[position]
                sMkt.storeRecentlyUsed(modInfo.itemID)
        self.savedRemovedDummies = sFit.commitChanges(self.fitID, recalc=cmd.needsGuiRecalc)
        wx.PostEvent(
            gui.mainFrame.MainFrame.getInstance(),
            GE.FitChanged(fitIDs=(self.fitID,), action='moddel', typeID=self.savedTypeIDs)
            if success and self.savedTypeIDs else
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
            GE.FitChanged(fitIDs=(self.fitID,), action='modadd', typeID=self.savedTypeIDs)
            if success and self.savedTypeIDs else
            GE.FitChanged(fitIDs=(self.fitID,)))
        return success
