import wx

from gui.cachingImageList import CachingImageList
from gui.builtinMarketBrowser.events import RECENTLY_USED_MODULES, CHARGES_FOR_FIT

from logbook import Logger

pyfalog = Logger(__name__)
_t = wx.GetTranslation


class MarketTree(wx.TreeCtrl):

    def __init__(self, parent, marketBrowser):
        wx.TreeCtrl.__init__(self, parent, style=wx.TR_DEFAULT_STYLE | wx.TR_HIDE_ROOT)
        pyfalog.debug("Initialize marketTree")
        self.root = self.AddRoot("root")

        self.imageList = CachingImageList(16, 16)
        self.SetImageList(self.imageList)

        self.sMkt = marketBrowser.sMkt
        self.marketBrowser = marketBrowser

        self.populateRoot()

        # Bind our lookup method to when the tree gets expanded
        self.Bind(wx.EVT_TREE_ITEM_EXPANDING, self.expandLookup)
        self.Bind(wx.EVT_TREE_ITEM_COLLAPSED, self.OnCollapsed)

    def isGroupShown(self, mktGrpID):
        """With slot filter active, only groups leading to compatible items are shown"""
        slotFilter = self.marketBrowser.slotFilter
        return slotFilter is None or mktGrpID in slotFilter.groupIDs

    def populateRoot(self):
        # Form market tree root
        sMkt = self.sMkt
        for mktGrp in sMkt.getMarketRoot():
            if not self.isGroupShown(mktGrp.ID):
                continue
            iconId = self.addImage(sMkt.getIconByMarketGroup(mktGrp))
            childId = self.AppendItem(self.root, mktGrp.name, iconId, data=mktGrp.ID)
            # All market groups which were never expanded are dummies, here we assume
            # that all root market groups are expandable
            self.AppendItem(childId, "dummy")
        self.SortChildren(self.root)

        # Add recently used modules node
        rumIconId = self.addImage("market_small", "gui")
        self.AppendItem(self.root, _t("Recently Used Items"), rumIconId, data=RECENTLY_USED_MODULES)
        # Add charges for active fitting node; charges never go into slots, so not shown while filtering by slot
        if self.marketBrowser.slotFilter is None:
            cffIconId = self.addImage("damagePattern_small", "gui")
            self.AppendItem(self.root, _t("Charges For Active Fit"), cffIconId, data=CHARGES_FOR_FIT)

    def rebuild(self):
        """Rebuild tree (e.g. after slot filter change), keeping expanded groups and selection where possible"""
        expanded = set()

        def collectExpanded(parent):
            child, cookie = self.GetFirstChild(parent)
            while child.IsOk():
                if self.IsExpanded(child):
                    expanded.add(self.GetItemData(child))
                    collectExpanded(child)
                child, cookie = self.GetNextChild(parent, cookie)

        collectExpanded(self.root)
        sel = self.GetSelection()
        selected = self.GetItemData(sel) if sel.IsOk() and sel != self.root else None

        self.Freeze()
        try:
            self.DeleteChildren(self.root)
            self.populateRoot()
            toSelect = None

            def restore(parent):
                nonlocal toSelect
                child, cookie = self.GetFirstChild(parent)
                while child.IsOk():
                    data = self.GetItemData(child)
                    if data is not None and data == selected:
                        toSelect = child
                    if data in expanded:
                        self.populateChildren(child)
                        self.Expand(child)
                        restore(child)
                    child, cookie = self.GetNextChild(parent, cookie)

            restore(self.root)
            if toSelect is not None:
                self.SelectItem(toSelect)
                self.EnsureVisible(toSelect)
        finally:
            self.Thaw()

    def addImage(self, iconFile, location="icons"):
        if iconFile is None:
            return -1
        return self.imageList.GetImageIndex(iconFile, location)

    def expandLookup(self, event):
        """Process market tree expands"""
        self.populateChildren(event.Item)

    def populateChildren(self, root):
        """Replace dummy child of market group with its actual contents"""
        child = self.GetFirstChild(root)[0]
        # If child of given market group is a dummy
        if child.IsOk() and self.GetItemText(child) == "dummy":
            # Delete it
            self.Delete(child)
            # And add real market group contents
            sMkt = self.sMkt
            currentMktGrp = sMkt.getMarketGroup(self.GetItemData(root), eager="children")

            for childMktGrp in sMkt.getMarketGroupChildren(currentMktGrp):
                # If market should have items but it doesn't, do not show it
                if sMkt.marketGroupValidityCheck(childMktGrp) is False:
                    continue
                if not self.isGroupShown(childMktGrp.ID):
                    continue
                icon = sMkt.getIconByMarketGroup(childMktGrp)
                iconId = -1 if icon is None else self.addImage(icon)
                try:
                    childId = self.AppendItem(root, childMktGrp.name, iconId, data=childMktGrp.ID)
                except (KeyboardInterrupt, SystemExit):
                    raise
                except Exception as e:
                    pyfalog.debug("Error appending item.")
                    pyfalog.debug(e)
                    continue
                if sMkt.marketGroupHasTypesCheck(childMktGrp) is False:
                    self.AppendItem(childId, "dummy")

            self.SortChildren(root)

    def OnCollapsed(self, event):
        self.CollapseAllChildren(event.Item)
        event.Skip()

    def jump(self, item):
        """Open market group and meta tab of given item"""
        sMkt = self.sMkt
        mg = sMkt.getMarketGroupByItem(item)

        jumpList = []
        while mg is not None:
            jumpList.append(mg.ID)
            mg = mg.parent

        for id in sMkt.ROOT_MARKET_GROUPS:
            if id in jumpList:
                jumpList = jumpList[:jumpList.index(id) + 1]

        item = self.root
        for i in range(len(jumpList) - 1, -1, -1):
            target = jumpList[i]
            child, cookie = self.GetFirstChild(item)
            while self.GetItemData(child) != target:
                child, cookie = self.GetNextChild(item, cookie)

            item = child
            self.Expand(item)

        self.SelectItem(item)
