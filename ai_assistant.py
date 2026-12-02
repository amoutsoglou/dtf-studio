"""
ai_assistant.py - Ο «AI βοηθός» του DTF Studio: ερωτήσεις στα ελληνικά για ρυθμίσεις και εκτύπωση.

Χρησιμοποιεί τις ΙΔΙΕΣ ρυθμίσεις με το «Πρότεινε ρυθμίσεις» (ai_suggest.py, αρχείο ai.json στο %APPDATA%/DTF_Studio):
πηγή (Ollama / 9router / άλλο OpenAI-συμβατό), διεύθυνση, κλειδί, μοντέλο. Αλλάζουν από «Ρυθμίσεις AI…».
Μόνο βιβλιοθήκες της Python (urllib): δεν χρειάζεται τίποτα επιπλέον στο exe.
"""
import json
import urllib.error
import urllib.request

import ai_suggest as S
from i18n import tr

SYSTEM_PROMPT = (
    tr("Είσαι ο βοηθός της εφαρμογής DTF Studio. Απαντάς ΣΥΝΤΟΜΑ, στα ελληνικά, πρακτικά. "
    "Η εφαρμογή ετοιμάζει εικόνες για εκτύπωση: DTF ρούχων (εκτυπωτής με ρολό 60 cm, Flexi) και UV DTF / "
    "απευθείας UV στον Grando UV 6090 (Flexi, κεφαλή 1 = λευκό, κεφαλή 2 = CMYK + βερνίκι). "
    "Λειτουργίες: DTF ρούχα (halftone, λευκό με choke, χωρίς βερνίκι/ανάγλυφο), Φύλλο DTF σε ρολό (gang sheet), "
    "Αυτοκόλλητο UV DTF (λευκό → χρώμα → βερνίκι, περίγραμμα 3-5 mm), Αυτοκόλλητο με ανάγλυφο, Φωτογραφία με "
    "ανάγλυφο (τραπέζι), Διπλής όψης (χρώμα πίσω καθρέφτης → λευκό → χρώμα μπροστά), Βαθμονόμηση ύψους. "
    "Βασικές τιμές: choke λευκού 0.15 mm, LPI ρούχα 30-45 / UV 50-65, ελάχιστη κουκκίδα 0.25 mm ρούχα / 0.2 mm UV, "
    "dot gain 10-15% μετά από δοκιμή, ασφαλές ύψος γραμμάτων ≥ 4-5 mm και γραμμές ≥ 1 mm, ανάλυση 200-300 DPI στο "
    "τελικό μέγεθος, ανάγλυφο έως ~1-1.5 mm. Spot ονόματα: βερνίκι RDG_GLOSS, λευκό όπως στο Flexi. "
    "Στο Flexi «RIP & Print»: ξετσέκαρε «Ignore overprint», τσέκαρε «Use Printer Spot Colors», color mode με "
    "λευκό/βερνίκι (π.χ. CMYKWV). Στην οθόνη το λευκό/βερνίκι φαίνονται πάνω από το χρώμα: είναι μόνο εμφάνιση. "
    "Μορφές: PDF, AI, EPS. Αν δεν ξέρεις κάτι σίγουρα, πες το και πρότεινε δοκιμή σε μικρό κομμάτι.")
)


def current():
    """(πηγή, μοντέλο) για εμφάνιση."""
    cfg = S.load_config()
    return S.SOURCES[cfg["source"]][0], cfg.get("model", "")


def _ollama_native(cfg, body, timeout):
    """Ollama με το δικό του API: ορίζουμε μικρό context (4K) ώστε ένα 7-8B μοντέλο να χωράει όλο σε κάρτα 8 GB
    (με 16K βγαίνει εν μέρει στον επεξεργαστή και αργεί πολύ). Το OpenAI-συμβατό /v1 δεν το επιτρέπει."""
    host = S.base_url(cfg)
    if host.endswith("/v1"):
        host = host[:-3]
    req = urllib.request.Request(host + "/api/chat", data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise S.AIError(tr('Σφάλμα από το Ollama ({0}): {1}', e.code, e.read().decode('utf-8', 'replace')[:300])) from e
    except urllib.error.URLError as e:
        if isinstance(e.reason, TimeoutError):
            raise S.AIError(tr('Δεν απάντησε σε {0} δευτερόλεπτα (βαρύ μοντέλο για τον υπολογιστή;)', int(timeout))) from e
        raise S.AIError(S._not_running_msg(cfg, host)) from e
    except (TimeoutError, OSError) as e:
        raise S.AIError(tr('Δεν απάντησε σε {0} δευτερόλεπτα (βαρύ μοντέλο για τον υπολογιστή;)', int(timeout))) from e


def chat(question, image_path=None, cfg=None, timeout=300.0):
    """Μία ερώτηση (προαιρετικά με εικόνα). Επιστρέφει το κείμενο της απάντησης."""
    cfg = cfg or S.load_config()
    if not cfg.get("model"):
        raise S.AIError(tr("Δεν έχει οριστεί μοντέλο: Ρυθμίσεις → Ρυθμίσεις AI…"))
    if S.SOURCES[cfg["source"]][2] and not cfg.get("key", "").strip():
        raise S.AIError(tr('Λείπει το κλειδί για {0}: Ρυθμίσεις → Ρυθμίσεις AI…', S.SOURCES[cfg['source']][0]))
    img64 = S._png_b64(image_path)[0] if image_path else None
    if cfg["source"] == "ollama":
        msg = {"role": "user", "content": question}
        if img64:
            msg["images"] = [img64]
        d = _ollama_native(cfg, {"model": cfg["model"], "stream": False, "keep_alive": "15m",
                                 "options": {"num_ctx": 4096},
                                 "messages": [{"role": "system", "content": SYSTEM_PROMPT}, msg]}, timeout)
        return (d.get("message") or {}).get("content", "").strip()
    content = question
    if img64:
        content = [{"type": "text", "text": question},
                   {"type": "image_url", "image_url": {"url": "data:image/png;base64," + img64}}]
    d = S._request(cfg, "/chat/completions",
                   {"model": cfg["model"], "temperature": 0.3,
                    "messages": [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": content}]},
                   timeout=timeout)
    try:
        return (d["choices"][0]["message"]["content"] or "").strip()
    except (KeyError, IndexError, TypeError) as e:
        raise S.AIError(tr('Απρόσμενη απάντηση: {0}', str(d)[:200])) from e
