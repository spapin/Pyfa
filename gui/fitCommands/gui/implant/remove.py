import wx
from service.fit import Fit

import gui.mainFrame
from gui import globalEvents as GE
from service.fitOps import InternalCommandHistory
from service.fitOps.calc.implant.remove import CalcRemoveImplantCommand
from service.market import Market


class GuiRemoveImplantsCommand(wx.Command):

    def __init__(self, fitID, positions):
        wx.Command.__init__(self, True, 'Remove Implants')
        self.internalHistory = InternalCommandHistory()
        self.fitID = fitID
        self.positions = positions

    def Do(self):
        sMkt = Market.getInstance()
        results = []
        for position in sorted(self.positions, reverse=True):
            cmd = CalcRemoveImplantCommand(fitID=self.fitID, position=position)
            results.append(self.internalHistory.submit(cmd))
            sMkt.storeRecentlyUsed(cmd.savedImplantInfo.itemID)
        success = any(results)
        sFit = Fit.getInstance()
        sFit.commitChanges(self.fitID)
        wx.PostEvent(gui.mainFrame.MainFrame.getInstance(), GE.FitChanged(fitIDs=(self.fitID,)))
        return success

    def Undo(self):
        success = self.internalHistory.undoAll()
        sFit = Fit.getInstance()
        sFit.commitChanges(self.fitID)
        wx.PostEvent(gui.mainFrame.MainFrame.getInstance(), GE.FitChanged(fitIDs=(self.fitID,)))
        return success
