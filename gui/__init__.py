# Layers below the GUI translate through utils.i18n and hand results of background work to the main thread
# through utils.events, without importing wx themselves. Plug wx into both as soon as any GUI module is
# imported (at startup that's before any translated text gets created or any worker thread starts).
# noinspection PyPackageRequirements
import wx

from utils import events, i18n

i18n.setTranslator(wx.GetTranslation)
events.setMainThreadDispatcher(wx.CallAfter)
