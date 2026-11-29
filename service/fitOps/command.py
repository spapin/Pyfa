"""
Undo-able fit operations without wx.

`Command` has the same interface as the subset of wx.Command used by pyfa (Do / Undo / CanUndo / GetName),
so operations work both inside `CommandHistory` and, wrapped by GUI commands, with wx.CommandProcessor.
"""


class Command:

    def __init__(self, canUndo=False, name=''):
        self._canUndo = canUndo
        self._name = name

    def CanUndo(self):
        return self._canUndo

    def GetName(self):
        return self._name

    def Do(self):
        raise NotImplementedError

    def Undo(self):
        raise NotImplementedError


class CommandHistory:
    """
    Records successfully done commands so a composite operation can be rolled back as a whole
    (this used to be wx.CommandProcessor wrapped by gui.fitCommands.helpers.InternalCommandHistory).
    """

    def __init__(self):
        self._done = []

    @property
    def commands(self):
        return list(self._done)

    def submit(self, command):
        """Do command; remember it only when it succeeded"""
        if not command.Do():
            return False
        self._done.append(command)
        return True

    def submitBatch(self, *commands):
        """Do all commands, or none: on first failure, undo the ones of this batch done so far"""
        doneHere = []
        for command in commands:
            if not self.submit(command):
                for commandToUndo in reversed(doneHere):
                    commandToUndo.Undo()
                    self._done.remove(commandToUndo)
                return False
            doneHere.append(command)
        return True

    def undoAll(self):
        """Undo everything, last first. If some undo fails, redo what was undone and report failure"""
        undoneCommands = []
        for commandToUndo in reversed(self._done):
            if commandToUndo.Undo():
                undoneCommands.append(commandToUndo)
            else:
                for commandToRedo in reversed(undoneCommands):
                    if not commandToRedo.Do():
                        break
                self._done.clear()
                return False
        self._done.clear()
        return True

    def __len__(self):
        return len(self._done)


# Name used by GUI commands, which keep a history of the operations they are composed of
InternalCommandHistory = CommandHistory
