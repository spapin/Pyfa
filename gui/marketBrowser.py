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

from collections import namedtuple

# noinspection PyPackageRequirements
import wx

import gui.globalEvents as GE
import gui.mainFrame
from eos.const import FittingSlot
from gui.builtinMarketBrowser.searchBox import SearchBox
from gui.builtinMarketBrowser.itemView import ItemView
from gui.builtinMarketBrowser.metaButton import MetaButton
from gui.builtinMarketBrowser.marketTree import MarketTree
from service.fit import Fit
from service.market import Market
from service.settings import MarketPriceSettings

from logbook import Logger

pyfalog = Logger(__name__)
_t = wx.GetTranslation

# Market shows only items which fit an empty slot of given type on the fit
SlotFilter = namedtuple('SlotFilter', ('fitID', 'slot', 'itemIDs', 'groupIDs'))


class MarketBrowser(wx.Panel):


    def __init__(self, parent):
        wx.Panel.__init__(self, parent)

        pyfalog.debug("Initialize marketBrowser")
        vbox = wx.BoxSizer(wx.VERTICAL)
        self.SetSizer(vbox)

        # Add a search box on top
        self.search = SearchBox(self)
        vbox.Add(self.search, 0, wx.EXPAND)

        # Bar telling that market shows only items for a fitting slot, with a way to stop that
        self.slotFilter = None
        self.slotFilterBar = wx.Panel(self)
        barSizer = wx.BoxSizer(wx.HORIZONTAL)
        self.slotFilterLabel = wx.StaticText(self.slotFilterBar, wx.ID_ANY, "")
        barSizer.Add(self.slotFilterLabel, 1, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, 5)
        clearBtn = wx.Button(self.slotFilterBar, wx.ID_ANY, _t("Show all"), style=wx.BU_EXACTFIT)
        clearBtn.SetToolTip(_t("Stop showing only items which fit the selected slot"))
        clearBtn.Bind(wx.EVT_BUTTON, lambda event: self.clearSlotFilter())
        barSizer.Add(clearBtn, 0, wx.ALL, 2)
        self.slotFilterBar.SetSizer(barSizer)
        self.slotFilterBar.Hide()
        vbox.Add(self.slotFilterBar, 0, wx.EXPAND)

        self.splitter = wx.SplitterWindow(self, style=wx.SP_LIVE_UPDATE)
        vbox.Add(self.splitter, 1, wx.EXPAND)

        # Grab service stuff and create child objects
        self.sMkt = Market.getInstance()
        self.settings = MarketPriceSettings.getInstance()
        self.__mode = 'normal'
        self.__normalBtnMap = {}
        self.marketView = MarketTree(self.splitter, self)
        self.itemView = ItemView(self.splitter, self)

        self.splitter.SplitHorizontally(self.marketView, self.itemView)
        self.splitter.SetMinimumPaneSize(250)

        # Setup our buttons for metaGroup selection
        # Same fix as for search box on macs,
        # need some pixels of extra space or everything clips and is ugly
        p = wx.Panel(self)
        box = wx.BoxSizer(wx.HORIZONTAL)
        p.SetSizer(box)
        vbox.Add(p, 0, wx.EXPAND)
        self.metaButtons = []
        btn = None
        for name in list(self.sMkt.META_MAP.keys()):
            btn = MetaButton(p, wx.ID_ANY, name.capitalize(), style=wx.BU_EXACTFIT)
            setattr(self, name, btn)
            box.Add(btn, 1, wx.ALIGN_CENTER)
            btn.Bind(wx.EVT_TOGGLEBUTTON, self.toggleMetaButton)
            btn.metaName = name
            self.metaButtons.append(btn)
        # Make itemview to set toggles according to list contents
        self.itemView.setToggles()

        p.SetMinSize((wx.SIZE_AUTO_WIDTH, btn.GetSize()[1] + 5))

        self.mainFrame = gui.mainFrame.MainFrame.getInstance()
        self.mainFrame.Bind(GE.FIT_CHANGED, self.onFitChangedSlotFilter)

    # ---- Filtering by fitting slot ----

    SLOT_LABELS = {
        FittingSlot.HIGH: "High slot",
        FittingSlot.MED: "Mid slot",
        FittingSlot.LOW: "Low slot",
        FittingSlot.RIG: "Rig slot",
        FittingSlot.SUBSYSTEM: "Subsystem slot",
        FittingSlot.SERVICE: "Service slot"}

    def setSlotFilter(self, fitID, slot):
        """Show only items (and market groups leading to them) which fit given empty slot of the fit"""
        if slot not in self.SLOT_LABELS:
            self.clearSlotFilter()
            return
        fit = Fit.getInstance().getFit(fitID)
        if fit is None or fit.ship is None:
            self.clearSlotFilter()
            return
        items = self.sMkt.getSlotCompatibleItems(fit, slot)
        newFilter = SlotFilter(
            fitID=fitID, slot=slot,
            itemIDs=frozenset(item.ID for item in items),
            groupIDs=frozenset(self.sMkt.getMarketGroupIDsForItems(items)))
        oldFilter = self.slotFilter
        if newFilter == oldFilter:
            return
        self.slotFilter = newFilter
        label = _t("{slot} items for {ship} ({count})").format(
            slot=_t(self.SLOT_LABELS[slot]), ship=fit.ship.item.name, count=len(newFilter.itemIDs))
        self.slotFilterLabel.SetLabel(label)
        self.slotFilterLabel.SetToolTip(label)
        if not self.slotFilterBar.IsShown():
            self.slotFilterBar.Show()
            self.Layout()
        # Tree structure only depends on market groups; skip rebuilding it if those didn't change
        if oldFilter is None or oldFilter.groupIDs != newFilter.groupIDs:
            self.marketView.rebuild()
        self.itemView.reloadItems()

    def clearSlotFilter(self):
        if self.slotFilter is None:
            return
        self.slotFilter = None
        self.slotFilterBar.Hide()
        self.Layout()
        self.marketView.rebuild()
        self.itemView.reloadItems()

    def onFitChangedSlotFilter(self, event):
        event.Skip()
        slotFilter = self.slotFilter
        if slotFilter is None:
            return
        activeFitID = self.mainFrame.getActiveFit()
        if activeFitID != slotFilter.fitID:
            # Filter was made for a fit which is not shown anymore
            self.clearSlotFilter()
        elif slotFilter.fitID in getattr(event, "fitIDs", ()):
            # Free hardpoints etc. may have changed
            self.setSlotFilter(slotFilter.fitID, slotFilter.slot)

    def toggleMetaButton(self, event):
        """Process clicks on toggle buttons"""
        clickedBtn = event.EventObject

        if wx.GetMouseState().GetModifiers() == wx.MOD_CONTROL:
            activeBtns = [btn for btn in self.metaButtons if btn.GetValue()]
            if activeBtns:
                clickedBtn.setUserSelection(clickedBtn.GetValue())
                self.itemView.filterItemStore()
            else:
                # Do 'nothing' if we're trying to turn last active button off
                # Keep button in the same state
                clickedBtn.setUserSelection(True)
        else:
            for btn in self.metaButtons:
                btn.setUserSelection(btn == clickedBtn)

            self.itemView.filterItemStore()

    def jump(self, item):
        # Item's market group may be hidden by slot filter
        if self.slotFilter is not None and item.ID not in self.slotFilter.itemIDs:
            self.clearSlotFilter()
        self.mode = 'normal'
        self.marketView.jump(item)
        setting = self.settings.get('marketMGJumpMode')
        itemMetaCat = self.sMkt.META_MAP_REVERSE[self.sMkt.getMetaGroupIdByItem(item)]
        # Enable item meta category
        if setting == 1:
            btn = getattr(self, itemMetaCat)
            if not btn.GetValue():
                btn.setUserSelection(True)
        # Enable item meta category, disable others
        elif setting == 2:
            tgtBtn = getattr(self, itemMetaCat)
            if not tgtBtn.GetValue():
                tgtBtn.setUserSelection(True)
            for btn in self.metaButtons:
                if btn is tgtBtn:
                    continue
                if btn.GetValue:
                    btn.setUserSelection(False)
        # Enable all meta categories
        elif setting == 3:
            for btn in self.metaButtons:
                if not btn.GetValue():
                    btn.setUserSelection(True)
        self.itemView.selectionMade('jump')

    @property
    def mode(self):
        return self.__mode

    @mode.setter
    def mode(self, newMode):
        oldMode = self.__mode
        if newMode == oldMode != 'search':
            return
        # Store meta button states when switching from normal
        if oldMode == 'normal':
            self.__normalBtnMap.clear()
            for btn in self.metaButtons:
                self.__normalBtnMap[btn] = btn.userSelected
        if newMode == 'search':
            self.marketView.UnselectAll()
        setting = self.settings.get('marketMGSearchMode')
        # We turn on all meta buttons for the duration of search/recents
        if setting == 1:
            if newMode in ('search', 'recent', 'charges'):
                for btn in self.metaButtons:
                    btn.setUserSelection(True)
            if newMode == 'normal':
                for btn, state in self.__normalBtnMap.items():
                    btn.setUserSelection(state)
        # We turn on all meta buttons permanently
        if setting == 2:
            for btn in self.metaButtons:
                btn.setUserSelection(True)
        self.__mode = newMode

