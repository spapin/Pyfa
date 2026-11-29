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

# noinspection PyPackageRequirements
import wx

from gui.viewColumn import ViewColumn
from service.market import Market

_t = wx.GetTranslation


class MetaInfo(ViewColumn):
    """Item meta level"""
    name = "Meta"

    def __init__(self, fittingView, params):
        ViewColumn.__init__(self, fittingView)
        self.sMkt = Market.getInstance()
        self.columnText = _t("Meta")
        self.mask = wx.LIST_MASK_TEXT

    @staticmethod
    def _item(stuff):
        item = getattr(stuff, "item", stuff)
        return item if getattr(item, "ID", None) is not None else None

    def getText(self, stuff):
        item = self._item(stuff)
        if item is None or item.metaLevel is None:
            return ""
        return str(item.metaLevel)

    def getSortValue(self, stuff):
        item = self._item(stuff)
        if item is None:
            return None
        # Meta level first; on ties use market's meta grouping (normal < faction < deadspace < officer)
        metaGroupID = self.sMkt.getMetaGroupIdByItem(item)
        return item.metaLevel or 0, self.sMkt.META_MAP_REVERSE_INDICES.get(metaGroupID, 0)

    def getToolTip(self, stuff):
        return _t("Meta level")


MetaInfo.register()
