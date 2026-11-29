"""
Translation hook for code below the GUI layer.

Non-GUI modules translate with `from utils.i18n import _t`. They must not import wx themselves (see the
import-linter contracts in pyproject.toml); the GUI installs the real translator (wx.GetTranslation) when
the gui package is imported, which happens before any translated text is created at startup. Without a
translator (tests, scripts) text is returned untranslated, with gettext-style plural selection.
"""

_translator = None


def setTranslator(translator):
    """Install function with wx.GetTranslation signature: (text) or (singular, plural, n), plus optional domain"""
    global _translator
    _translator = translator


def _t(text, *args):
    if _translator is not None:
        return _translator(text, *args)
    # Plural form call: _t(singular, plural, n)
    if len(args) >= 2 and isinstance(args[0], str) and isinstance(args[1], int):
        return text if args[1] == 1 else args[0]
    return text
