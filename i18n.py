"""
i18n.py - Language layer for DTF Studio (English / Ελληνικά).

The source strings in the code are Greek; ``lang_en.py`` maps them to English.
Language: env var DTF_LANG, else "lang" in %APPDATA%/DTF_Studio/settings.json, else English.
Templates use str.format placeholders: tr("Ready {0}", x).
"""
import json
import os

LANGUAGES = {"en": "English", "el": "Ελληνικά"}


def _detect():
    v = os.environ.get("DTF_LANG", "")
    if v in LANGUAGES:
        return v
    try:
        p = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "DTF_Studio", "settings.json")
        with open(p, encoding="utf-8") as f:
            v = json.load(f).get("lang", "")
        if v in LANGUAGES:
            return v
    except (OSError, ValueError, AttributeError):
        pass
    return "en"


LANG = _detect()
_EN = None


def tr(s, *args, **kw):
    """Translate a (Greek) source string to the current language, then fill the placeholders."""
    global _EN
    if LANG == "en":
        if _EN is None:
            try:
                from lang_en import EN
            except ImportError:
                EN = {}
            _EN = EN
        s = _EN.get(s, s)
    return s.format(*args, **kw) if (args or kw) else s
