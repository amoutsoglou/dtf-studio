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

AI_FILE = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "DTF_Studio", "ai.json")

SOURCES = {   # κωδικός → (όνομα, προεπιλεγμένη διεύθυνση, χρειάζεται κλειδί)
    "ollama": ("Ollama (τοπικά, δωρεάν)", "http://127.0.0.1:11434/v1", False),
    "9router": ("9router (τοπικός router)", "http://localhost:20128/v1", True),
    "custom": ("Άλλο OpenAI-συμβατό", "https://openrouter.ai/api/v1", True),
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
        return ("Το Ollama δεν τρέχει. Ανοίξτε το (ή τρέξτε το Εγκατάσταση_AI.bat) και πατήστε ξανά.")
    if src == "9router" or ":20128" in url:
        return ("Το 9router δεν τρέχει. Σε τερματικό: 9router  (εγκατάσταση μία φορά: npm install -g 9router).")
    return f"Δεν υπάρχει σύνδεση με {url}."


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
            raise AIError(f"Λάθος ή κενό κλειδί ({e.code}). {detail}") from e
        if e.code == 429:
            raise AIError("Πολλά αιτήματα ή τελείωσε το όριο/πίστωση (429).") from e
        raise AIError(f"Σφάλμα από τον πάροχο ({e.code}): {detail}") from e
    except urllib.error.URLError as e:
        raise AIError(_not_running_msg(cfg, url)) from e
    except (TimeoutError, OSError) as e:
        raise AIError(f"Δεν απάντησε εγκαίρως ({url}): {e}") from e
    except ValueError as e:
        raise AIError("Η απάντηση δεν ήταν JSON.") from e


def list_models(cfg: dict) -> list:
    data = _request(cfg, "/models", timeout=5.0)
    items = (data.get("data") or data.get("models") or []) if isinstance(data, dict) else []
    return [str(it.get("id") or it.get("name") or "") for it in items if isinstance(it, dict)]


def status(cfg: dict):
    """(έτοιμο, μήνυμα, μοντέλα) — για να ενεργοποιείται/σβήνει το κουμπί."""
    if SOURCES[cfg["source"]][2] and not cfg.get("key", "").strip():
        return False, f"AI: λείπει το κλειδί για {SOURCES[cfg['source']][0]} (Ρυθμίσεις → AI…)", []
    try:
        names = [n for n in list_models(cfg) if n]
    except AIError as e:
        return False, "AI: " + str(e), []
    if not names:
        return False, "AI: συνδέθηκε, αλλά δεν υπάρχει μοντέλο.", []
    model = cfg.get("model") or ""
    if model and model not in names and cfg["source"] == "ollama":
        return False, f"AI: το μοντέλο {model} δεν υπάρχει στο Ollama (Ρυθμίσεις → AI…)", names
    if not model:
        return False, "AI: διαλέξτε μοντέλο (Ρυθμίσεις → AI…)", names
    return True, f"AI: έτοιμο · {model}", names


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
        raise AIError("Το μοντέλο δεν επέστρεψε JSON.")
    try:
        return json.loads(t[i:j + 1])
    except ValueError as e:
        raise AIError("Το μοντέλο επέστρεψε χαλασμένο JSON.") from e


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
            raise AIError(f"Απρόσμενη απάντηση: {str(data)[:200]}") from e
        try:
            cleaned = _clean(_extract_json(text))
        except AIError as e:
            last = e
            continue
        if "mode" in cleaned:
            return cleaned, size
        last = AIError("Το μοντέλο δεν πρότεινε λειτουργία.")
    raise last or AIError("Καμία έγκυρη απάντηση.")


# ------------------------------------------------------------------ ελληνικές εξηγήσεις
TYPE_GR = {"photo": "φωτογραφία", "logo": "λογότυπο", "illustration": "σχέδιο/εικονογράφηση",
           "text": "κείμενο", "mixed": "μικτό (εικόνα + κείμενο)"}
BG_GR = {"transparent": "ήδη διάφανο", "white": "λευκό", "black": "μαύρο", "solid_color": "μονόχρωμο",
         "photo": "μέρος της φωτογραφίας"}
WHY = {
    ("mode", "dtf"): "Μεταφορά σε ρούχο: halftone και λευκό με choke, χωρίς βερνίκι/ανάγλυφο.",
    ("mode", "sticker"): "Καθαρό περίγραμμα: ταιριάζει σε αυτοκόλλητο UV DTF με λευκό περίγραμμα και βερνίκι.",
    ("mode", "sticker_relief"): "Αυτοκόλλητο με υφή: λίγα περάσματα λευκού για ύψος. Κάντε πρώτα δοκιμή.",
    ("mode", "photo_relief"): "Φωτογραφία: τυπώνεται απευθείας στο τραπέζι με ύψος από τις λεπτομέρειες.",
    ("mode", "double"): "Για διάφανα (γυαλί, ακρυλικό): χρώμα και από τις δύο πλευρές.",
    ("remove_bg", ""): "Το φόντο μένει (φωτογραφία ή ήδη διάφανο).",
    ("remove_bg", "auto"): "Μονόχρωμο φόντο: αφαιρείται αυτόματα από το χρώμα των άκρων.",
    ("remove_bg", "white"): "Καθαρό λευκό φόντο: γίνεται διάφανο.",
    ("remove_bg", "black"): "Καθαρό μαύρο φόντο: γίνεται διάφανο.",
    ("knockout", ""): "Χωρίς knockout.",
    ("knockout", "black"): "Για μαύρο ύφασμα: το μαύρο του σχεδίου αφήνεται στο ύφασμα (λιγότερο μελάνι).",
    ("knockout", "white"): "Για λευκό ύφασμα: το λευκό του σχεδίου αφήνεται στο ύφασμα.",
    ("halftone", "am"): "Κουκκίδες AM: καθαρές άκρες για λογότυπα, κείμενο, επίπεδα χρώματα.",
    ("halftone", "fm"): "Stochastic FM: πιο ομαλές διαβαθμίσεις σε φωτογραφίες.",
    ("emboss_from", "bright"): "Ανάγλυφο: τα ανοιχτά σημεία σηκώνονται.",
    ("emboss_from", "dark"): "Ανάγλυφο: τα σκούρα σημεία σηκώνονται.",
    ("emboss_from", "detail"): "Ανάγλυφο από λεπτομέρειες/υφή (καλύτερο για φωτογραφίες).",
    ("emboss_from", "edges"): "Ανάγλυφο μόνο στα περιγράμματα.",
}
LABEL = {"mode": "Λειτουργία", "remove_bg": "Αφαίρεση φόντου", "knockout": "Knockout",
         "halftone": "Τρόπος halftone", "emboss_from": "Από πού το ύψος"}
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
            shown = choice_labels.get(key, {}).get(val, val or "Όχι")
        why = WHY.get((field, val), "")
        if field == "halftone" and s.get("halftone_fixed"):
            why += " (Το AI πρότεινε FM· η εφαρμογή το άλλαξε σε AM επειδή είναι λογότυπο/κείμενο.)"
        items.append((field, val, LABEL[field], shown, why))

    warns = []
    if width_cm:                                       # αριθμητικός έλεγχος: όχι από το μοντέλο
        dpi = size[0] / (width_cm / 2.54)
        if dpi < 150:
            warns.append(f"Χαμηλή ανάλυση: {size[0]}×{size[1]} px σε {width_cm:g} cm ≈ {dpi:.0f} DPI "
                         "(θέλει ≥ 150, ιδανικά 300). Θα βγει θολό/«σκαλωτό».")
        elif dpi < 250:
            warns.append(f"Μέτρια ανάλυση: ≈ {dpi:.0f} DPI σε {width_cm:g} cm. Εντάξει για ρούχο, οριακό για αυτοκόλλητο.")
    if s.get("small_text"):
        warns.append("Μικρά γράμματα: σε μικρό μέγεθος μπορεί να μη βγουν. Μετά τη δημιουργία δείτε "
                     "«Έλεγχος λεπτών γραμμών» στην προεπισκόπηση.")
    if s.get("thin_lines"):
        warns.append("Λεπτές γραμμές: κρατήστε τσεκαρισμένο το «Λεπτές γραμμές» (καρτέλα Λευκό) για να μην "
                     "χαθεί το λευκό από κάτω.")
    if s.get("dark_fabric") and mode == "dtf" and s.get("knockout") != "black":
        warns.append("Φαίνεται για σκούρο ύφασμα: σκεφτείτε knockout «Το μαύρο γίνεται διάφανο».")
    summary = "Το AI βλέπει: " + TYPE_GR.get(s.get("image_type", ""), "εικόνα")
    if s.get("background"):
        summary += f", φόντο {BG_GR.get(s['background'], s['background'])}"
    return items, warns, summary + "."
