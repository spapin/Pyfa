# =============================================================================
# Copyright (C) 2010 Diego Duclos
#
# This file is part of pyfa.
#
# pyfa is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# pyfa is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with pyfa.  If not, see <http://www.gnu.org/licenses/>.
# =============================================================================

"""
Tree presentation of the fittings browser: ship group -> ship -> fit, all in one
control, as an alternative to drilling down through the card lists.
"""

# noinspection PyPackageRequirements
import wx
from logbook import Logger

import gui.fitCommands as cmd
import gui.globalEvents as GE
from gui.cachingImageList import CachingImageList
from service.fit import Fit
from service.market import Market
from .events import FitSelected

pyfalog = Logger(__name__)
_t = wx.GetTranslation

GROUP = 'group'
SHIP = 'ship'
FIT = 'fit'
DUMMY = 'dummy'


class ShipTree(wx.TreeCtrl):

    def __init__(self, shipBrowser):
        wx.TreeCtrl.__init__(
            self, shipBrowser,
            style=wx.TR_DEFAULT_STYLE | wx.TR_HIDE_ROOT | wx.TR_EDIT_LABELS | wx.TR_SINGLE)
        self.shipBrowser = shipBrowser
        self.mainFrame = shipBrowser.mainFrame
        self.sMkt = Market.getInstance()
        self.root = self.AddRoot("root")

        self.imageList = CachingImageList(16, 16)
        self.SetImageList(self.imageList)

        # {shipID: fit count}, refreshed on every rebuild
        self.fitCounts = {}
        # {group ID: [ships]}, gamedata does not change while running
        self.groupShipsCache = {}
        # {fitID: (fit name, ship name, modified, notes)}, filled as ships get expanded
        self.fitInfo = {}
        self.rebuildPending = False

        self.Bind(wx.EVT_TREE_ITEM_EXPANDING, self.OnExpanding)
        self.Bind(wx.EVT_TREE_ITEM_ACTIVATED, self.OnActivated)
        self.Bind(wx.EVT_TREE_ITEM_MENU, self.OnItemMenu)
        self.Bind(wx.EVT_TREE_KEY_DOWN, self.OnKeyDown)
        self.Bind(wx.EVT_TREE_BEGIN_LABEL_EDIT, self.OnBeginLabelEdit)
        self.Bind(wx.EVT_TREE_END_LABEL_EDIT, self.OnEndLabelEdit)
        self.Bind(wx.EVT_TREE_ITEM_GETTOOLTIP, self.OnGetTooltip)
        self.Bind(wx.EVT_TREE_BEGIN_DRAG, self.OnBeginDrag)
        self.Bind(wx.EVT_TREE_END_DRAG, self.OnEndDrag)
        self.Bind(wx.EVT_MIDDLE_UP, self.OnMiddleUp)
        self.mainFrame.Bind(GE.FIT_RENAMED, self.OnFitRenamed)
        self.mainFrame.Bind(GE.FIT_REMOVED, self.OnFitRemoved)

        self.draggedFitID = None

    # ---- Data helpers ----

    def _kind(self, item):
        if not item or not item.IsOk() or item == self.root:
            return None, None
        data = self.GetItemData(item)
        if not data:
            return None, None
        return data[0], data[1]

    def _hideEmpty(self):
        return self.shipBrowser.filterShipsWithNoFits

    def _getGroupShips(self, group):
        ships = self.groupShipsCache.get(group.ID)
        if ships is None:
            ships = sorted(self.sMkt.getItemsByGroup(group), key=self._raceNameKey)
            self.groupShipsCache[group.ID] = ships
        return ships

    def _raceNameKey(self, ship):
        order = self.shipBrowser.RACE_ORDER
        raceIdx = order.index(ship.race) if ship.race in order else len(order)
        return raceIdx, ship.name

    @staticmethod
    def _label(name, count):
        return "{} ({})".format(name, count) if count else name

    def _shipIcon(self, ship):
        if ship.race:
            iconId = self.imageList.GetImageIndex("race_{}_small".format(ship.race), "gui")
            if iconId != -1:
                return iconId
        return self.imageList.GetImageIndex("ship_small", "gui")

    # ---- Building ----

    def rebuild(self):
        """Rebuild whole tree from current data, keeping expanded nodes and selection"""
        self.rebuildPending = False
        expanded, selected = self._saveState()
        self.Freeze()
        try:
            self.DeleteChildren(self.root)
            self.fitInfo.clear()
            self.fitCounts = dict(Fit.getInstance().countAllFitsGroupedByShip())
            groupIcon = self.imageList.GetImageIndex("ship_small", "gui")
            groups = sorted(self.sMkt.getShipRoot(), key=lambda g: (g.displayName or g.name or ""))
            for group in groups:
                ships = self._getGroupShips(group)
                if not ships:
                    continue
                count = sum(self.fitCounts.get(ship.ID, 0) for ship in ships)
                if count == 0 and self._hideEmpty():
                    continue
                groupItem = self.AppendItem(
                    self.root, self._label(group.displayName or group.name, count), groupIcon, data=(GROUP, group.ID))
                if count:
                    self.SetItemBold(groupItem, True)
                self.AppendItem(groupItem, "", data=(DUMMY, None))
            self._restoreState(expanded, selected)
        finally:
            self.Thaw()

    def scheduleRebuild(self):
        """Coalesce several refresh requests coming in a row into one rebuild"""
        if self.rebuildPending:
            return
        self.rebuildPending = True
        wx.CallAfter(self._delayedRebuild)

    def _delayedRebuild(self):
        if not self or not self.rebuildPending:
            return
        self.rebuild()

    def _populate(self, item):
        """Replace dummy child of a group or ship with actual contents"""
        child, _ = self.GetFirstChild(item)
        if not child.IsOk() or self._kind(child)[0] != DUMMY:
            return
        self.Delete(child)
        kind, ID = self._kind(item)
        if kind == GROUP:
            self._populateGroup(item, ID)
        elif kind == SHIP:
            self._populateShip(item, ID)

    def _populateGroup(self, groupItem, groupID):
        group = self.sMkt.getGroup(groupID)
        for ship in self._getGroupShips(group):
            count = self.fitCounts.get(ship.ID, 0)
            if count == 0 and self._hideEmpty():
                continue
            shipItem = self.AppendItem(
                groupItem, self._label(ship.name, count), self._shipIcon(ship), data=(SHIP, ship.ID))
            if count:
                self.SetItemBold(shipItem, True)
                self.AppendItem(shipItem, "", data=(DUMMY, None))

    def _populateShip(self, shipItem, shipID):
        ship = self.sMkt.getItem(shipID)
        fitIcon = self.imageList.GetImageIndex("fit_small", "gui")
        fits = sorted(Fit.getInstance().getFitsWithShip(shipID), key=lambda f: (f[1] or "").lower())
        for fitID, name, booster, timestamp, notes, graphicID in fits:
            self.fitInfo[fitID] = (name, ship.name if ship else "", timestamp, notes)
            self.AppendItem(shipItem, name, fitIcon, data=(FIT, fitID))

    # ---- State keeping and lookup ----

    def _iterChildren(self, item):
        child, cookie = self.GetFirstChild(item)
        while child.IsOk():
            yield child
            child, cookie = self.GetNextChild(item, cookie)

    def _saveState(self):
        expanded = set()
        for groupItem in self._iterChildren(self.root):
            if self.IsExpanded(groupItem):
                expanded.add(self.GetItemData(groupItem))
                for shipItem in self._iterChildren(groupItem):
                    if self._kind(shipItem)[0] == SHIP and self.IsExpanded(shipItem):
                        expanded.add(self.GetItemData(shipItem))
        selection = self.GetSelection()
        selected = self.GetItemData(selection) if selection.IsOk() and selection != self.root else None
        return expanded, selected

    def _restoreState(self, expanded, selected):
        for groupItem in list(self._iterChildren(self.root)):
            if self.GetItemData(groupItem) not in expanded:
                continue
            self._populate(groupItem)
            self.Expand(groupItem)
            for shipItem in list(self._iterChildren(groupItem)):
                if self.GetItemData(shipItem) in expanded:
                    self._populate(shipItem)
                    self.Expand(shipItem)
        if selected is not None:
            item = self._findLoaded(selected)
            if item is not None:
                self.SelectItem(item)

    def _findLoaded(self, data, parent=None):
        """Find already loaded node with given data, without populating anything"""
        parent = parent if parent is not None else self.root
        for child in self._iterChildren(parent):
            if self.GetItemData(child) == data:
                return child
            found = self._findLoaded(data, child)
            if found is not None:
                return found
        return None

    def _findChild(self, parent, data):
        self._populate(parent)
        for child in self._iterChildren(parent):
            if self.GetItemData(child) == data:
                return child
        return None

    def revealGroup(self, groupID):
        groupItem = self._findChild(self.root, (GROUP, groupID))
        if groupItem is None:
            return None
        self._populate(groupItem)
        self.Expand(groupItem)
        self.SelectItem(groupItem)
        self.ScrollTo(groupItem)
        return groupItem

    def revealShip(self, shipID):
        ship = self.sMkt.getItem(shipID)
        if ship is None:
            return None
        group = self.sMkt.getGroupByItem(ship)
        groupItem = self._findChild(self.root, (GROUP, group.ID)) if group is not None else None
        if groupItem is None:
            return None
        self.Expand(groupItem)
        shipItem = self._findChild(groupItem, (SHIP, shipID))
        if shipItem is None:
            return None
        if self.ItemHasChildren(shipItem):
            self._populate(shipItem)
            self.Expand(shipItem)
        self.SelectItem(shipItem)
        self.EnsureVisible(shipItem)
        return shipItem

    def revealFit(self, fitID, shipID, editName=False):
        shipItem = self.revealShip(shipID)
        if shipItem is None:
            return
        fitItem = self._findChild(shipItem, (FIT, fitID))
        if fitItem is None:
            return
        self.SelectItem(fitItem)
        self.EnsureVisible(fitItem)
        self.SetFocus()
        if editName:
            wx.CallAfter(self._editLabelSafe, fitItem)

    def _editLabelSafe(self, item):
        if self and item.IsOk():
            self.EditLabel(item)

    # ---- Events ----

    def OnExpanding(self, event):
        self._populate(event.GetItem())
        event.Skip()

    def OnActivated(self, event):
        kind, ID = self._kind(event.GetItem())
        if kind == FIT:
            self.openFit(ID)
        else:
            event.Skip()

    def OnMiddleUp(self, event):
        item, flags = self.HitTest(event.GetPosition())
        kind, ID = self._kind(item)
        if kind == FIT and flags & (wx.TREE_HITTEST_ONITEMLABEL | wx.TREE_HITTEST_ONITEMICON):
            self.SelectItem(item)
            self.openFit(ID, newTab=True)
        else:
            event.Skip()

    def OnKeyDown(self, event):
        keycode = event.GetKeyCode()
        item = self.GetSelection()
        kind, ID = self._kind(item)
        if keycode == wx.WXK_F2 and kind == FIT:
            self.EditLabel(item)
        elif keycode in (wx.WXK_DELETE, wx.WXK_NUMPAD_DELETE) and kind == FIT:
            self.deleteFit(ID, askConfirm=not wx.GetKeyState(wx.WXK_SHIFT))
        else:
            event.Skip()

    def OnBeginLabelEdit(self, event):
        if self._kind(event.GetItem())[0] != FIT:
            event.Veto()

    def OnEndLabelEdit(self, event):
        if event.IsEditCancelled():
            return
        kind, fitID = self._kind(event.GetItem())
        newName = event.GetLabel().strip()
        oldName = self.fitInfo.get(fitID, (None,))[0]
        if kind != FIT or not newName:
            event.Veto()
            return
        if newName != oldName:
            self.mainFrame.command.Submit(cmd.GuiRenameFitCommand(fitID, newName))

    def OnGetTooltip(self, event):
        if not Fit.getInstance().serviceFittingOptions["showShipBrowserTooltip"]:
            return
        kind, ID = self._kind(event.GetItem())
        if kind == FIT and ID in self.fitInfo:
            name, shipName, timestamp, notes = self.fitInfo[ID]
            lines = [name, shipName]
            if timestamp:
                lines.append(_t("Modified: {}").format(timestamp.strftime("%Y-%m-%d %H:%M")))
            if notes:
                lines.append('─' * 20)
                lines.append(notes[:197] + '...' if len(notes) > 200 else notes)
            event.SetToolTip("\n".join(lines))
        elif kind == SHIP:
            ship = self.sMkt.getItem(ID)
            if ship is not None and ship.traits is not None:
                event.SetToolTip("{}\n{}\n{}".format(ship.name, '─' * 20, ship.traits.display))

    def OnBeginDrag(self, event):
        kind, ID = self._kind(event.GetItem())
        if kind == FIT:
            self.draggedFitID = ID
            event.Allow()

    def OnEndDrag(self, event):
        fitID = self.draggedFitID
        self.draggedFitID = None
        if fitID is None:
            return
        # Hand the fit over to whichever window under the cursor accepts fit drops,
        # the same way card list items do it
        wnd, _ = wx.FindWindowAtPointer()
        while wnd is not None:
            handler = getattr(wnd, "handleDrag", None)
            if handler:
                handler("fit", fitID)
                break
            wnd = wnd.Parent

    def OnFitRenamed(self, event):
        event.Skip()
        item = self._findLoaded((FIT, event.fitID))
        if item is None:
            return
        fit = Fit.getInstance().getFit(event.fitID, basic=True)
        if fit is None:
            return
        _, shipName, timestamp, notes = self.fitInfo.get(event.fitID, (None, "", None, None))
        self.fitInfo[event.fitID] = (fit.name, shipName, timestamp, notes)
        self.SetItemText(item, fit.name)
        self.SortChildren(self.GetItemParent(item))

    def OnCompareItems(self, item1, item2):
        # Only fit names are re-sorted after renames, everything else is inserted in order
        text1 = self.GetItemText(item1).lower()
        text2 = self.GetItemText(item2).lower()
        return (text1 > text2) - (text1 < text2)

    def OnFitRemoved(self, event):
        event.Skip()
        if self.IsShown():
            self.scheduleRebuild()

    # ---- Context menu & actions ----

    def OnItemMenu(self, event):
        item = event.GetItem()
        kind, ID = self._kind(item)
        if kind is None:
            return
        self.SelectItem(item)
        menu = wx.Menu()

        def addItem(label, handler):
            menuItem = menu.Append(wx.ID_ANY, label)
            self.Bind(wx.EVT_MENU, lambda evt: handler(), menuItem)

        if kind == FIT:
            activeFitID = self.mainFrame.getActiveFit()
            addItem(_t("Open"), lambda: self.openFit(ID))
            addItem(_t("Open in new tab"), lambda: self.openFit(ID, newTab=True))
            if activeFitID is not None:
                addItem(_t("Project onto Active Fit"), lambda: self.projectFit(ID))
                addItem(_t("Add Command Booster"), lambda: self.addCommandFit(ID))
            menu.AppendSeparator()
            addItem(_t("Rename"), lambda: self.EditLabel(item))
            addItem(_t("Copy"), lambda: self.copyFit(ID))
            addItem(_t("Delete"), lambda: self.deleteFit(ID, askConfirm=not wx.GetKeyState(wx.WXK_SHIFT)))
        elif kind == SHIP:
            addItem(_t("New fitting"), lambda: self.newFit(ID))
        if kind in (GROUP, SHIP):
            if menu.GetMenuItemCount():
                menu.AppendSeparator()
            addItem(_t("Collapse all"), self.collapseAll)

        self.PopupMenu(menu)
        menu.Destroy()

    def collapseAll(self):
        for groupItem in self._iterChildren(self.root):
            self.CollapseAllChildren(groupItem)

    def selectedShipID(self):
        item = self.GetSelection()
        kind, ID = self._kind(item)
        if kind == SHIP:
            return ID
        if kind == FIT:
            return self._kind(self.GetItemParent(item))[1]
        return None

    def openFit(self, fitID, newTab=False):
        if newTab:
            wx.PostEvent(self.mainFrame, FitSelected(fitID=fitID, startup=2))
        else:
            wx.PostEvent(self.mainFrame, FitSelected(fitID=fitID))

    def projectFit(self, fitID):
        activeFitID = self.mainFrame.getActiveFit()
        if activeFitID is None:
            return
        command = cmd.GuiAddProjectedFitsCommand(fitID=activeFitID, projectedFitIDs=[fitID], amount=1)
        if self.mainFrame.command.Submit(command):
            self.mainFrame.additionsPane.select("Projected")

    def addCommandFit(self, fitID):
        activeFitID = self.mainFrame.getActiveFit()
        if activeFitID is None:
            return
        if self.mainFrame.command.Submit(cmd.GuiAddCommandFitsCommand(fitID=activeFitID, commandFitIDs=[fitID])):
            self.mainFrame.additionsPane.select("Command")

    def newFit(self, shipID=None):
        shipID = shipID if shipID is not None else self.selectedShipID()
        if shipID is None:
            return
        ship = self.sMkt.getItem(shipID)
        if ship is None:
            return
        fitID = Fit.getInstance().newFit(shipID, "%s fit" % ship.name)
        self._afterFitCreated(fitID, shipID)

    def copyFit(self, fitID):
        shipID = self.selectedShipID()
        newFitID = Fit.getInstance().copyFit(fitID)
        self._afterFitCreated(newFitID, shipID)

    def _afterFitCreated(self, fitID, shipID):
        wx.PostEvent(self.mainFrame, FitSelected(fitID=fitID))
        self.rebuild()
        if shipID is not None:
            self.revealFit(fitID, shipID, editName=True)

    def deleteFit(self, fitID, askConfirm=True):
        if askConfirm:
            with wx.MessageDialog(
                self.GetTopLevelParent(), _t("Do you really want to delete this fit?"), _t("Confirm Delete"),
                wx.YES | wx.NO | wx.ICON_QUESTION
            ) as dlg:
                if dlg.ShowModal() != wx.ID_YES:
                    return
        pyfalog.debug("Deleting fit {} from ship tree", fitID)
        Fit.getInstance().deleteFit(fitID)
        # Tree gets rebuilt when this event comes back to us
        wx.PostEvent(self.mainFrame, GE.FitRemoved(fitID=fitID))
