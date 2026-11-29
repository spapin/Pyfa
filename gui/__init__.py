# Layers below the GUI translate through utils.i18n without importing wx; plug wx translations into it as
# soon as any GUI module is imported (at startup that's before any translated text gets created)
# noinspection PyPackageRequirements
import wx

from utils import i18n

i18n.setTranslator(wx.GetTranslation)
