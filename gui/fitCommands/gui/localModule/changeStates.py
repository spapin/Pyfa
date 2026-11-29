import wx

import gui.mainFrame
from gui import globalEvents as GE
from service.fitOps.calc.module.localChangeStates import CalcChangeLocalModuleStatesCommand
from service.fitOps import InternalCommandHistory, restoreRemovedDummies
from service.fit import Fit


class GuiChangeLocalModuleStatesCommand(wx.Command):

    def __init__(self, fitID, mainPosition, positions, click):
        wx.Command.__init__(self, True, 'Change Local Module States')
        self.internalHistory = InternalCommandHistory()
        self.fitID = fitID
        self.mainPosition = mainPosition
        self.positions = positions
        self.click = click
        self.savedRemovedDummies = None

    def Do(self):
        cmd = CalcChangeLocalModuleStatesCommand(
            fitID=self.fitID,
            mainPosition=self.mainPosition,
            positions=self.positions,
            click=self.click)
        success = self.internalHistory.submit(cmd)
        sFit = Fit.getInstance()
        self.savedRemovedDummies = sFit.commitChanges(self.fitID, recalc=cmd.needsGuiRecalc)
        wx.PostEvent(gui.mainFrame.MainFrame.getInstance(), GE.FitChanged(fitIDs=(self.fitID,)))
        return success

    def Undo(self):
        sFit = Fit.getInstance()
        fit = sFit.getFit(self.fitID)
        restoreRemovedDummies(fit, self.savedRemovedDummies)
        success = self.internalHistory.undoAll()
        sFit.commitChanges(self.fitID)
        wx.PostEvent(gui.mainFrame.MainFrame.getInstance(), GE.FitChanged(fitIDs=(self.fitID,)))
        return success
