import wx

import gui.globalEvents as GE
import gui.mainFrame
from service.fitOps.calc.fitRename import CalcFitRenameCommand
from service.fitOps import InternalCommandHistory
from service.fit import Fit


class GuiRenameFitCommand(wx.Command):

    def __init__(self, fitID, name):
        wx.Command.__init__(self, True, 'Rename Fit')
        self.internalHistory = InternalCommandHistory()
        self.fitID = fitID
        self.name = name

    def Do(self):
        cmd = CalcFitRenameCommand(fitID=self.fitID, name=self.name)
        success = self.internalHistory.submit(cmd)
        Fit.commit()
        wx.PostEvent(gui.mainFrame.MainFrame.getInstance(), GE.FitRenamed(fitID=self.fitID))
        return success

    def Undo(self):
        success = self.internalHistory.undoAll()
        Fit.commit()
        wx.PostEvent(gui.mainFrame.MainFrame.getInstance(), GE.FitRenamed(fitID=self.fitID))
        return success
