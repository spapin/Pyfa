from service.fitOps.command import Command
from logbook import Logger

from service.fit import Fit


pyfalog = Logger(__name__)


class CalcChangeImplantLocationCommand(Command):

    def __init__(self, fitID, source):
        Command.__init__(self, True, 'Change Implant Location')
        self.fitID = fitID
        self.source = source
        self.savedSource = None

    def Do(self):
        pyfalog.debug('Doing changing of implant source to {} for fit {}'.format(self.fitID, self.source))
        fit = Fit.getInstance().getFit(self.fitID)
        self.savedSource = fit.implantSource
        if self.source == self.savedSource:
            return False
        fit.implantSource = self.source
        return True

    def Undo(self):
        cmd = CalcChangeImplantLocationCommand(fitID=self.fitID, source=self.savedSource)
        return cmd.Do()
