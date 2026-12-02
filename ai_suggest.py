"""«Πρότεινε ρυθμίσεις» με AI για το DTF Studio.

Ένας πελάτης OpenAI-συμβατού API (`/v1/chat/completions`), οπότε η ίδια ρύθμιση δουλεύει με:
  - Ollama τοπικά          http://127.0.0.1:11434/v1   (δωρεάν, χωρίς ίντερνετ, χωρίς κλειδί)
  - 9router τοπικά         http://localhost:20128/v1   (κλειδί από το dashboard του)
  - οποιοδήποτε άλλο OpenAI-συμβατό (OpenRouter, LM Studio, OpenAI…)

Το μοντέλο απαντά μόνο με κωδικούς (JSON). Οι ελληνικές εξηγήσεις και οι αριθμητικοί έλεγχοι
(ανάλυση) γίνονται εδώ, ώστε να δουλεύουν και τα μικρά τοπικά μοντέλα. Άγνωστες τιμές απορρίπτονται.
Ρύθμιση: %APPDATA%\\DTF_Studio\\ai.json (τη γράφει και το Εγκατάσταση_AI.bat).
"""
from __future__ import annotations

import base64
import io
import json
import os
import urllib.error
import urllib.request
from i18n import tr

AI_FILE = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "DTF_Studio", "ai.json")

SOURCES = {   # κωδικός → (όνομα, προεπιλεγμένη διεύθυνση, χρειάζεται κλειδί)
    "ollama": (tr("Ollama (τοπικά, δωρεάν)"), "http://127.0.0.1:11434/v1", False),
    "9router": (tr("9router (τοπικός router)"), "http://localhost:20128/v1", True),
    "custom": (tr("Άλλο OpenAI-συμβατό"), "https://openrouter.ai/api/v1", True),
}


class AIError(Exception):
    pass


# ------------------------------------------------------------------ ρύθμιση
def load_config() -> dict:
    cfg = {"source": "ollama", "url": "", "key": "", "model": ""}
    try:
        with open(AI_FILE, encoding="utf-8") as f:
            saved = json.load(f)
    except (OSError, ValueError):
        saved = {}
    cfg.update({k: str(v) for k, v in saved.items() if k in cfg and v is not None})
    if not cfg["url"] and saved.get("host"):          # παλιά μορφή του Εγκατάσταση_AI.bat
        cfg["url"] = str(saved["host"]).rstrip("/") + "/v1"
    if cfg["source"] not in SOURCES:
        cfg["source"] = "ollama"
    return cfg


def save_config(cfg: dict):
    os.makedirs(os.path.dirname(AI_FILE), exist_ok=True)
    data = {k: cfg.get(k, "") for k in ("source", "url", "key", "model")}
    with open(AI_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def base_url(cfg: dict) -> str:
    url = (cfg.get("url") or SOURCES[cfg.get("source", "ollama")][1]).strip().rstrip("/")
    return url


def _headers(cfg):
    h = {"Content-Type": "application/json"}
    if cfg.get("key", "").strip():
        h["Authorization"] = "Bearer " + cfg["key"].strip()
    return h


def _not_running_msg(cfg, url):
    src = cfg.get("source")
    if src == "ollama" or ":11434" in url:
        return (tr("Το Ollama δεν τρέχει. Ανοίξτε το (ή τρέξτε το Εγκατάσταση_AI.bat) και πατήστε ξανά."))
    if src == "9router" or ":20128" in url:
        return (tr("Το 9router δεν τρέχει. Σε τερματικό: 9router  (εγκατάσταση μία φορά: npm install -g 9router)."))
    return tr('Δεν υπάρχει σύνδεση με {0}.', url)


def _request(cfg, path, body=None, timeout=10.0):
    url = base_url(cfg)
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url + path, data=data, headers=_headers(cfg),
                                 method="POST" if body is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            detail = e.read().decode("utf-8", "replace")[:300]
        except Exception:  # noqa: BLE001
            detail = ""
        if e.code in (401, 403):
            raise AIError(tr('Λάθος ή κενό κλειδί ({0}). {1}', e.code, detail)) from e
        if e.code == 429:
            raise AIError(tr("Πολλά αιτήματα ή τελείωσε το όριο/πίστωση (429).")) from e
        raise AIError(tr('Σφάλμα από τον πάροχο ({0}): {1}', e.code, detail)) from e
    except urllib.error.URLError as e:
        raise AIError(_not_running_msg(cfg, url)) from e
    except (TimeoutError, OSError) as e:
        raise AIError(tr('Δεν απάντησε εγκαίρως ({0}): {1}', url, e)) from e
    except ValueError as e:
        raise AIError(tr("Η απάντηση δεν ήταν JSON.")) from e


def list_models(cfg: dict) -> list:
    data = _request(cfg, "/models", timeout=5.0)
    items = (data.get("data") or data.get("models") or []) if isinstance(data, dict) else []
    return [str(it.get("id") or it.get("name") or "") for it in items if isinstance(it, dict)]


def status(cfg: dict):
    """(έτοιμο, μήνυμα, μοντέλα) — για να ενεργοποιείται/σβήνει το κουμπί."""
    if SOURCES[cfg["source"]][2] and not cfg.get("key", "").strip():
        return False, tr('AI: λείπει το κλειδί για {0} (Ρυθμίσεις → AI…)', SOURCES[cfg['source']][0]), []
    try:
        names = [n for n in list_models(cfg) if n]
    except AIError as e:
        return False, "AI: " + str(e), []
    if not names:
        return False, tr("AI: συνδέθηκε, αλλά δεν υπάρχει μοντέλο."), []
    model = cfg.get("model") or ""
    if model and model not in names and cfg["source"] == "ollama":
        return False, tr('AI: το μοντέλο {0} δεν υπάρχει στο Ollama (Ρυθμίσεις → AI…)', model), names
    if not model:
        return False, tr("AI: διαλέξτε μοντέλο (Ρυθμίσεις → AI…)"), names
    return True, tr('AI: έτοιμο · {0}', model), names


# ------------------------------------------------------------------ προτάσεις
MODES_OK = ("dtf", "sticker", "sticker_relief", "photo_relief", "double")
FIELDS = {   # κωδικός → επιτρεπτές τιμές (ό,τι άλλο απορρίπτεται)
    "image_type": ("photo", "logo", "illustration", "text", "mixed"),
    "background": ("transparent", "white", "black", "solid_color", "photo"),
    "mode": MODES_OK,
    "remove_bg": ("", "auto", "white", "black"),
    "knockout": ("", "black", "white"),
    "halftone": ("am", "fm"),
    "emboss_from": ("bright", "dark", "detail", "edges"),
}

SYSTEM = """You are a prepress assistant for a UV DTF / DTF print shop. Look at the image and reply with ONLY
one JSON object (no markdown) with exactly these keys and allowed values:
{
 "image_type": "photo" | "logo" | "illustration" | "text" | "mixed",
 "background": "transparent" | "white" | "black" | "solid_color" | "photo",
 "mode": "dtf" | "sticker" | "sticker_relief" | "photo_relief" | "double",
 "remove_bg": "" | "auto" | "white" | "black",
 "knockout": "" | "black" | "white",
 "halftone": "am" | "fm",
 "emboss_from": "bright" | "dark" | "detail" | "edges",
 "small_text": true | false,
 "thin_lines": true | false,
 "dark_fabric": true | false
}
Guidance:
- mode: dtf = garment transfer; sticker = UV DTF sticker (logos, illustrations with a clear outline);
  sticker_relief = sticker with raised texture; photo_relief = photo printed directly on a hard surface with relief;
  double = double-sided print for glass/acrylic. Photos usually -> photo_relief, logos/illustrations -> sticker.
- remove_bg: "" for full photos (keep everything); "auto" when there is a plain single-colour background;
  "white"/"black" when the background is clearly pure white/black; "" if already transparent.
- knockout: only for garments with a design meant for black ("black") or white ("white") fabric, else "".
- halftone: "fm" for photographs with smooth gradients, "am" for logos, text, flat art.
- emboss_from: "detail" for photos, "bright" or "edges" for logos.
- small_text / thin_lines: true if there is text smaller than ~2 mm or hairlines when printed ~8 cm wide.
"""


def _png_b64(path, max_side=896) -> tuple[str, tuple]:
    from PIL import Image, ImageOps
    img = Image.open(path)
    img.load()
    img = ImageOps.exif_transpose(img)
    size = img.size
    img = img.convert("RGBA")
    img.thumbnail((max_side, max_side))
    # διάφανο → σκακιέρα, για να «δει» το μοντέλο ότι δεν υπάρχει φόντο
    bg = Image.new("RGB", img.size, (255, 255, 255))
    s = 16
    from PIL import ImageDraw
    d = ImageDraw.Draw(bg)
    for y in range(0, img.size[1], s):
        for x in range(0, img.size[0], s):
            if (x // s + y // s) % 2:
                d.rectangle((x, y, x + s - 1, y + s - 1), fill=(204, 204, 204))
    bg.paste(img, mask=img.split()[3])
    buf = io.BytesIO()
    bg.save(buf, "PNG")
    return base64.standard_b64encode(buf.getvalue()).decode(), size


def _extract_json(text: str) -> dict:
    t = (text or "").strip()
    i, j = t.find("{"), t.rfind("}")
    if i < 0 or j <= i:
        raise AIError(tr("Το μοντέλο δεν επέστρεψε JSON."))
    try:
        return json.loads(t[i:j + 1])
    except ValueError as e:
        raise AIError(tr("Το μοντέλο επέστρεψε χαλασμένο JSON.")) from e


def _clean(raw: dict) -> dict:
    """Κρατά μόνο γνωστές τιμές (αυστηρή επικύρωση)."""
    out = {}
    for k, allowed in FIELDS.items():
        v = raw.get(k)
        v = "" if v is None else str(v).strip().lower()
        if v in ("none", "null", "no", "off"):
            v = ""
        if v in allowed:
            out[k] = v
    for k in ("small_text", "thin_lines", "dark_fabric"):
        if isinstance(raw.get(k), bool):
            out[k] = raw[k]
    # κανόνας της εφαρμογής: λογότυπα/κείμενο θέλουν καθαρές άκρες → AM, ό,τι κι αν είπε το μοντέλο
    if out.get("image_type") in ("logo", "text") and out.get("halftone") == "fm":
        out["halftone"] = "am"
        out["halftone_fixed"] = True
    return out


def ask_model(cfg: dict, path: str, timeout=600.0) -> tuple[dict, tuple]:
    img64, size = _png_b64(path)
    body = {"model": cfg.get("model", ""), "temperature": 0.1,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": SYSTEM},
                         {"role": "user", "content": [
                             {"type": "text", "text": "Suggest print settings for this image. JSON only."},
                             {"type": "image_url", "image_url": {"url": "data:image/png;base64," + img64}}]}]}
    last = None
    for attempt in range(2):
        try:
            data = _request(cfg, "/chat/completions", body, timeout=timeout)
        except AIError as e:
            # μερικοί πάροχοι (μέσω 9router) δεν δέχονται response_format: ξανά χωρίς αυτό
            if attempt == 0 and "response_format" in str(e):
                body.pop("response_format", None)
                continue
            raise
        try:
            text = data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as e:
            raise AIError(tr('Απρόσμενη απάντηση: {0}', str(data)[:200])) from e
        try:
            cleaned = _clean(_extract_json(text))
        except AIError as e:
            last = e
            continue
        if "mode" in cleaned:
            return cleaned, size
        last = AIError(tr("Το μοντέλο δεν πρότεινε λειτουργία."))
    raise last or AIError(tr("Καμία έγκυρη απάντηση."))


# ------------------------------------------------------------------ ελληνικές εξηγήσεις
TYPE_GR = {"photo": tr("φωτογραφία"), "logo": tr("λογότυπο"), "illustration": tr("σχέδιο/εικονογράφηση"),
           "text": tr("κείμενο"), "mixed": tr("μικτό (εικόνα + κείμενο)")}
BG_GR = {"transparent": tr("ήδη διάφανο"), "white": tr("λευκό"), "black": tr("μαύρο"), "solid_color": tr("μονόχρωμο"),
         "photo": tr("μέρος της φωτογραφίας")}
WHY = {
    ("mode", "dtf"): tr("Μεταφορά σε ρούχο: halftone και λευκό με choke, χωρίς βερνίκι/ανάγλυφο."),
    ("mode", "sticker"): tr("Καθαρό περίγραμμα: ταιριάζει σε αυτοκόλλητο UV DTF με λευκό περίγραμμα και βερνίκι."),
    ("mode", "sticker_relief"): tr("Αυτοκόλλητο με υφή: λίγα περάσματα λευκού για ύψος. Κάντε πρώτα δοκιμή."),
    ("mode", "photo_relief"): tr("Φωτογραφία: τυπώνεται απευθείας στο τραπέζι με ύψος από τις λεπτομέρειες."),
    ("mode", "double"): tr("Για διάφανα (γυαλί, ακρυλικό): χρώμα και από τις δύο πλευρές."),
    ("remove_bg", ""): tr("Το φόντο μένει (φωτογραφία ή ήδη διάφανο)."),
    ("remove_bg", "auto"): tr("Μονόχρωμο φόντο: αφαιρείται αυτόματα από το χρώμα των άκρων."),
    ("remove_bg", "white"): tr("Καθαρό λευκό φόντο: γίνεται διάφανο."),
    ("remove_bg", "black"): tr("Καθαρό μαύρο φόντο: γίνεται διάφανο."),
    ("knockout", ""): tr("Χωρίς knockout."),
    ("knockout", "black"): tr("Για μαύρο ύφασμα: το μαύρο του σχεδίου αφήνεται στο ύφασμα (λιγότερο μελάνι)."),
    ("knockout", "white"): tr("Για λευκό ύφασμα: το λευκό του σχεδίου αφήνεται στο ύφασμα."),
    ("halftone", "am"): tr("Κουκκίδες AM: καθαρές άκρες για λογότυπα, κείμενο, επίπεδα χρώματα."),
    ("halftone", "fm"): tr("Stochastic FM: πιο ομαλές διαβαθμίσεις σε φωτογραφίες."),
    ("emboss_from", "bright"): tr("Ανάγλυφο: τα ανοιχτά σημεία σηκώνονται."),
    ("emboss_from", "dark"): tr("Ανάγλυφο: τα σκούρα σημεία σηκώνονται."),
    ("emboss_from", "detail"): tr("Ανάγλυφο από λεπτομέρειες/υφή (καλύτερο για φωτογραφίες)."),
    ("emboss_from", "edges"): tr("Ανάγλυφο μόνο στα περιγράμματα."),
}
LABEL = {"mode": tr("Λειτουργία"), "remove_bg": tr("Αφαίρεση φόντου"), "knockout": "Knockout",
         "halftone": tr("Τρόπος halftone"), "emboss_from": tr("Από πού το ύψος")}
RELIEF_MODES = ("sticker_relief", "photo_relief")


def build_suggestions(s: dict, size: tuple, width_cm: float | None, mode_titles: dict, choice_labels: dict):
    """→ (λίστα [(πεδίο, τιμή, ετικέτα, τιμή_ελληνικά, εξήγηση)], λίστα προειδοποιήσεων, περίληψη)."""
    items = []
    mode = s.get("mode")
    for field in ("mode", "remove_bg", "knockout", "halftone", "emboss_from"):
        if field not in s:
            continue
        if field == "emboss_from" and mode not in RELIEF_MODES:
            continue
        if field == "knockout" and mode != "dtf" and s[field] == "":
            continue
        val = s[field]
        if field == "mode":
            shown = mode_titles.get(val, val)
        else:
            key = "mode" if field == "halftone" else field
            shown = choice_labels.get(key, {}).get(val, val or tr("Όχι"))
        why = WHY.get((field, val), "")
        if field == "halftone" and s.get("halftone_fixed"):
            why += tr(" (Το AI πρότεινε FM· η εφαρμογή το άλλαξε σε AM επειδή είναι λογότυπο/κείμενο.)")
        items.append((field, val, LABEL[field], shown, why))

    warns = []
    if width_cm:                                       # αριθμητικός έλεγχος: όχι από το μοντέλο
        dpi = size[0] / (width_cm / 2.54)
        if dpi < 150:
            warns.append(tr('Χαμηλή ανάλυση: {0}×{1} px σε {2:g} cm ≈ {3:.0f} DPI (θέλει ≥ 150, ιδανικά 300). Θα βγει θολό/«σκαλωτό».', size[0], size[1], width_cm, dpi))
        elif dpi < 250:
            warns.append(tr('Μέτρια ανάλυση: ≈ {0:.0f} DPI σε {1:g} cm. Εντάξει για ρούχο, οριακό για αυτοκόλλητο.', dpi, width_cm))
    if s.get("small_text"):
        warns.append(tr("Μικρά γράμματα: σε μικρό μέγεθος μπορεί να μη βγουν. Μετά τη δημιουργία δείτε "
                     "«Έλεγχος λεπτών γραμμών» στην προεπισκόπηση."))
    if s.get("thin_lines"):
        warns.append(tr("Λεπτές γραμμές: κρατήστε τσεκαρισμένο το «Λεπτές γραμμές» (καρτέλα Λευκό) για να μην "
                     "χαθεί το λευκό από κάτω."))
    if s.get("dark_fabric") and mode == "dtf" and s.get("knockout") != "black":
        warns.append(tr("Φαίνεται για σκούρο ύφασμα: σκεφτείτε knockout «Το μαύρο γίνεται διάφανο»."))
    summary = tr("Το AI βλέπει: ") + TYPE_GR.get(s.get("image_type", ""), tr("εικόνα"))
    if s.get("background"):
        summary += tr(', φόντο {0}', BG_GR.get(s['background'], s['background']))
    return items, warns, summary + "."
