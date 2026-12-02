#!/usr/bin/env python3
"""
dtf_halftone.py - Προετοιμασία εικόνας για DTF / UV DTF με halftone.

Τι κάνει:
  1. (προαιρετικά) βγάζει μονόχρωμο φόντο (π.χ. το «ψεύτικο» διάφανο / λευκό φόντο του ChatGPT)
  2. αλλάζει μέγεθος στο τελικό μέγεθος εκτύπωσης (cm @ DPI)
  3. (προαιρετικά) knockout: το σκούρο (ή ανοιχτό) χρώμα γίνεται διάφανο, ώστε να φαίνεται το ύφασμα
  4. ΜΕΤΑΤΡΕΠΕΙ ΚΑΘΕ ΗΜΙΔΙΑΦΑΝΕΙΑ ΣΕ ΚΟΥΚΚΙΔΕΣ (halftone) -> το alpha γίνεται 100% ή 0%,
     άρα η λευκή μελάνη δεν «βγαίνει» στις σκιές/fades και δεν μένουν θολές άκρες
  5. καθαρίζει πολύ μικρές κουκκίδες που δεν πιάνει η σκόνη (DTF) / που ξεκολλάνε (UV DTF)
  6. βγάζει: τελικό PNG, λευκό underbase με choke, μάσκα βερνικιού (UV DTF) και previews

Χρήση (παραδείγματα):
  python dtf_halftone.py logo.png --width-cm 25
  python dtf_halftone.py chatgpt.png --remove-bg auto --knockout black --width-cm 28 --lpi 35
  python dtf_halftone.py sticker.png --uv --width-cm 8 --lpi 60 --choke-mm 0.15

Απαιτήσεις: Python 3.9+, pip install pillow numpy opencv-python scipy
"""
import argparse
import os
import sys
import tempfile

import numpy as np
from PIL import Image
from i18n import tr

try:
    import cv2
except ImportError:
    sys.exit(tr("Λείπει το opencv:  pip install opencv-python"))
try:
    from scipy import ndimage
except ImportError:
    sys.exit(tr("Λείπει το scipy:  pip install scipy"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from flexi_pdf import write_flexi_pdf, write_job_files, write_eps, eps_pages


class UserError(Exception):
    """Λάθος ρύθμιση από τον χρήστη: μήνυμα χωρίς traceback (στη γραμμή εντολών και στην εφαρμογή)."""


# ----------------------------------------------------------------------------
# Βοηθητικά
# ----------------------------------------------------------------------------
def mm_to_px(mm, dpi):
    return mm / 25.4 * dpi


def load_rgba(path):
    from PIL import ImageOps
    try:
        img = Image.open(path)
        img.load()
    except (OSError, ValueError) as ex:
        raise UserError(tr('Δεν ανοίγει η εικόνα: {0} ({1})', path, ex))
    img = ImageOps.exif_transpose(img)      # φωτογραφίες κινητού: σωστός προσανατολισμός
    if img.mode in ("I;16", "I;16B", "I;16L", "I"):
        img = img.point(lambda v: v / 256).convert("L")
    return np.asarray(img.convert("RGBA")).astype(np.float32) / 255.0


def save_rgba(arr, path, dpi):
    out = (np.clip(arr, 0, 1) * 255 + 0.5).astype(np.uint8)
    Image.fromarray(out, "RGBA").save(path, dpi=(dpi, dpi), optimize=True)


def luminance(rgb):
    return rgb[..., 0] * 0.299 + rgb[..., 1] * 0.587 + rgb[..., 2] * 0.114


# ----------------------------------------------------------------------------
# 1. Αφαίρεση φόντου (flood fill από τις άκρες, ώστε να μη «φαγωθούν» εσωτερικά λευκά)
# ----------------------------------------------------------------------------
def color_to_alpha(rgb, bg):
    """Όπως το 'Color to Alpha' του GIMP: βρίσκει πόση «αδιαφάνεια» χρειάζεται ώστε
    χρώμα*alpha + bg*(1-alpha) = αρχικό. Έτσι ένα fade προς το φόντο γίνεται πραγματική διαφάνεια."""
    diff = rgb - bg
    lim = np.where(diff > 0, 1 - bg, bg)                 # πόσο μακριά μπορεί να πάει κάθε κανάλι
    a = np.max(np.abs(diff) / np.maximum(lim, 1e-6), axis=-1)
    a = np.clip(a, 0, 1)
    fg = bg + diff / np.maximum(a[..., None], 1e-6)
    return np.clip(fg, 0, 1), a


def remove_background(rgba, mode, tol, method="c2a", opaque=0.85):
    rgb = rgba[..., :3]
    h, w = rgb.shape[:2]
    if mode == "auto":
        border = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]])
        bg = np.median(border, axis=0)
    elif mode == "white":
        bg = np.array([1.0, 1.0, 1.0])
    elif mode == "black":
        bg = np.array([0.0, 0.0, 0.0])
    else:  # hex χρώμα π.χ. #f0f0f0 ή #fff
        hx = mode.lstrip("#")
        if len(hx) == 3:
            hx = "".join(c * 2 for c in hx)
        try:
            if len(hx) != 6:
                raise ValueError
            bg = np.array([int(hx[i:i + 2], 16) / 255.0 for i in (0, 2, 4)])
        except ValueError:
            raise UserError(tr("Άγνωστο χρώμα φόντου '{0}': βάλε auto, white, black ή #rrggbb", mode))

    if method == "c2a":
        fg, a_c2a = color_to_alpha(rgb, bg)
        # ΣΥΜΠΑΓΗ ΧΡΩΜΑΤΑ vs FADE: το color-to-alpha δίνει < 100% σε κάθε χρώμα που δεν απέχει «τελείως» από το
        # φόντο (π.χ. σκούρο μπλε σε λευκό = 80%), οπότε ένα λογότυπο θα γινόταν όλο κουκκίδες. Γι' αυτό συγκρίνουμε
        # κάθε pixel με το ΔΙΚΟ ΤΟΥ πλήρες χρώμα: pixels με το ίδιο «καθαρό» χρώμα (fg) ανήκουν στην ίδια ομάδα·
        # αν η ομάδα έχει μεγάλη επιφάνεια στη μέγιστη ένταση, αυτή η ένταση = 100% (συμπαγές), και μόνο ό,τι
        # είναι πιο αχνό (άκρες, λάμψεις, σκιές) μένει μισοδιάφανο.
        h0, w0 = a_c2a.shape
        q = np.clip((fg * 11 + 0.5).astype(np.int32), 0, 11)
        bins = (q[..., 0] * 144 + q[..., 1] * 12 + q[..., 2]).ravel()
        acq = np.clip((a_c2a.ravel() * 64).astype(np.int32), 0, 63)
        # ιστόγραμμα έντασης ανά ομάδα χρώματος: το συμπαγές χρώμα είναι ένα «πλατό» (πολλά pixels στην ίδια ένταση).
        # Οι λίγες πιο σκούρες άκρες/θόρυβος JPEG δεν μετράνε. Οι λάμψεις/σκιές δεν έχουν πλατό → μένουν fade.
        hist = np.bincount(bins * 64 + acq, minlength=1728 * 64).reshape(1728, 64)
        hist[:, :10] = 0                                    # αχνά pixels (< ~15%) δεν ορίζουν συμπαγές χρώμα
        peak = hist.argmax(1)
        peak_n = hist[np.arange(1728), peak]
        total = hist.sum(1)
        solid_bin = (peak_n >= max(50, int(0.002 * h0 * w0))) & (peak_n >= 0.2 * np.maximum(total, 1))
        denom_bin = np.where(solid_bin, (peak + 1) / 64.0, 1.0).astype(np.float32)
        denom = denom_bin[bins].reshape(h0, w0)
        rel = np.clip(a_c2a / np.maximum(denom, 1e-6), 0, 1)
        # περιοχή που «επικοινωνεί» με την άκρη χωρίς να περάσει από συμπαγές χρώμα:
        # εκεί εφαρμόζεται το color-to-alpha. Λευκά γράμματα κλεισμένα μέσα σε σχέδιο μένουν λευκά.
        soft_zone = (rel < opaque).astype(np.uint8)
        lab, _ = ndimage.label(soft_zone)
        edge_labels = np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))
        zone = np.isin(lab, edge_labels[edge_labels > 0])
        # κλιμάκωση: ό,τι έχει κάλυψη >= opaque γίνεται 100% αδιαφανές, και το χρώμα υπολογίζεται
        # με την ίδια διαφάνεια -> συνεχής μετάβαση από fade σε συμπαγές, χωρίς «δαχτυλίδια»
        a_new = np.clip(rel / opaque, 0, 1)
        fg2 = np.clip(bg + (rgb - bg) / np.maximum(a_new[..., None], 1e-6), 0, 1)
        rgba = rgba.copy()
        rgba[zone, :3] = fg2[zone]
        rgba[zone, 3] = np.minimum(rgba[zone, 3], a_new[zone])
        rgba[zone & (a_c2a < tol * 0.5), 3] = 0            # θόρυβος/jpeg γύρω από το φόντο
        print(tr('  φόντο (color-to-alpha): χρώμα {0}, επηρεάστηκε {1:.1f}% της εικόνας', np.round(bg * 255).astype(int), zone.mean() * 100))
        return rgba

    dist = np.sqrt(((rgb - bg) ** 2).sum(-1))           # 0..~1.7
    candidate = (dist < tol).astype(np.uint8)
    # κρατάμε μόνο τις περιοχές φόντου που ακουμπάνε στην άκρη της εικόνας
    lab, _ = ndimage.label(candidate)
    edge_labels = np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))
    edge_labels = edge_labels[edge_labels > 0]
    bgmask = np.isin(lab, edge_labels)

    # μαλακή μετάβαση στην άκρη (θα γίνει μετά halftone, όχι θολό)
    soft = np.clip((dist - tol * 0.5) / (tol * 0.5 + 1e-6), 0, 1)
    edge_zone = cv2.dilate(bgmask.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    new_alpha = rgba[..., 3].copy()
    new_alpha[bgmask] = 0
    ring = edge_zone & ~bgmask
    new_alpha[ring] = np.minimum(new_alpha[ring], soft[ring])
    rgba = rgba.copy()
    rgba[..., 3] = new_alpha
    print(tr('  φόντο: χρώμα {0}, αφαιρέθηκε {1:.1f}% της εικόνας', np.round(bg * 255).astype(int), bgmask.mean() * 100))
    return rgba


# ----------------------------------------------------------------------------
# 2. Resize στο μέγεθος εκτύπωσης
# ----------------------------------------------------------------------------
def resize_to_print(rgba, width_cm, height_cm, dpi):
    h, w = rgba.shape[:2]
    if width_cm:
        new_w = int(round(width_cm / 2.54 * dpi))
        new_h = int(round(h * new_w / w))
    elif height_cm:
        new_h = int(round(height_cm / 2.54 * dpi))
        new_w = int(round(w * new_h / h))
    else:
        print(tr('  μέγεθος: {0}x{1}px = {2:.1f}x{3:.1f} cm @ {4} DPI (χωρίς αλλαγή)', w, h, w / dpi * 2.54, h / dpi * 2.54, dpi))
        return rgba
    eff = w / (new_w / dpi)
    if eff < 150:
        print(tr('  ⚠ χαμηλή ανάλυση: η εικόνα αντιστοιχεί σε ~{0:.0f} DPI στο τελικό μέγεθος (καλό: 200-300). Θα φαίνεται θολή/«σκαλωτή» - βρες μεγαλύτερο αρχείο ή μίκρυνε το μέγεθος', eff))
    # premultiplied resize για να μη βγουν σκούρα/άσπρα περιγράμματα
    pm = rgba.copy()
    pm[..., :3] *= pm[..., 3:4]
    interp = cv2.INTER_LANCZOS4 if new_w > w else cv2.INTER_AREA
    pm = cv2.resize(pm, (new_w, new_h), interpolation=interp)
    pm = np.clip(pm, 0, 1)
    a = pm[..., 3:4]
    rgb = np.where(a > 1e-4, pm[..., :3] / np.maximum(a, 1e-4), 0)
    out = np.concatenate([np.clip(rgb, 0, 1), a], -1)
    print(tr('  μέγεθος: {0}x{1}px = {2:.1f}x{3:.1f} cm @ {4} DPI', new_w, new_h, new_w / dpi * 2.54, new_h / dpi * 2.54, dpi))
    return out


# ----------------------------------------------------------------------------
# 3. Knockout χρώματος υφάσματος
# ----------------------------------------------------------------------------
def knockout(rgba, which, start, end):
    """Τα σκούρα (black) ή ανοιχτά (white) χρώματα γίνονται σταδιακά διάφανα.
    start/end: τιμές φωτεινότητας 0..1. Για black: <=start τελείως διάφανο, >=end τελείως αδιαφανές."""
    lum = luminance(rgba[..., :3])
    if which == "black":
        keep = np.clip((lum - start) / max(end - start, 1e-6), 0, 1)
    else:  # white
        keep = np.clip(((1 - lum) - start) / max(end - start, 1e-6), 0, 1)
    rgba = rgba.copy()
    rgba[..., 3] *= keep
    return rgba


# ----------------------------------------------------------------------------
# 4. Halftone του alpha
# ----------------------------------------------------------------------------
def _spot_cdf(shape):
    """Επιστρέφει συνάρτηση που μετατρέπει την τιμή spot σε ομοιόμορφο threshold (γραμμική κάλυψη)."""
    n = 512
    u, v = np.meshgrid((np.arange(n) + 0.5) / n, (np.arange(n) + 0.5) / n)
    s = _spot(u, v, shape).ravel()
    s_sorted = np.sort(s)
    def to_threshold(vals):
        return np.searchsorted(s_sorted, vals).astype(np.float32) / s_sorted.size
    return to_threshold


def _spot(u, v, shape):
    """u, v στο [0,1) μέσα στο κελί. Μικρή τιμή = «ανάβει» πρώτο (κέντρο κουκκίδας)."""
    du, dv = u - 0.5, v - 0.5
    if shape == "round":
        # euclidean dot: στρογγυλή κουκκίδα που ενώνεται σε σκακιέρα στο 50%
        return -(np.cos(2 * np.pi * du) + np.cos(2 * np.pi * dv))
    if shape == "square":
        return np.maximum(np.abs(du), np.abs(dv))
    if shape == "diamond":
        return np.abs(du) + np.abs(dv)
    if shape == "line":
        return np.abs(dv)
    if shape == "cross":
        # δύο κάθετες σειρές γραμμών (crosshatch): ανάβει πρώτα κοντά σε όποια γραμμή είναι πιο κοντά
        return np.minimum(np.abs(du), np.abs(dv))
    raise ValueError(shape)


# κυματιστά σχήματα: ίδιο spot με line/cross, αλλά οι γραμμές λυγίζουν σε ημίτονο
WAVE_BASE = {"wave": "line", "crosswave": "cross"}


def am_threshold_map(h, w, cell_px, angle_deg, shape, wave_amp=0.35, wave_len=4.0):
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    a = np.deg2rad(angle_deg)
    xr = (xx * np.cos(a) + yy * np.sin(a)) / cell_px
    yr = (-xx * np.sin(a) + yy * np.cos(a)) / cell_px
    base = WAVE_BASE.get(shape, shape)
    if shape in WAVE_BASE:
        # wave_amp: πλάτος κύματος σε κελιά, wave_len: μήκος κύματος σε κελιά.
        # Η μετατόπιση δεν αλλάζει την κατανομή των u/v, άρα η κάλυψη μένει γραμμική.
        k = 2 * np.pi / max(wave_len, 0.5)
        x0, y0 = xr, yr                      # και οι δύο μετατοπίσεις από τις αρχικές συντεταγμένες
        yr = y0 + wave_amp * np.sin(k * x0)
        if shape == "crosswave":
            xr = x0 + wave_amp * np.sin(k * y0)
    u, v = xr - np.floor(xr), yr - np.floor(yr)
    s = _spot(u, v, base)
    return _spot_cdf(base)(s)


def bayer_threshold_map(h, w, n=8):
    m = np.array([[0]])
    while m.shape[0] < n:
        m = np.block([[4 * m, 4 * m + 2], [4 * m + 3, 4 * m + 1]])
    m = (m + 0.5) / m.size
    return np.tile(m, (h // n + 1, w // n + 1))[:h, :w].astype(np.float32)


def fs_dither(values):
    """Floyd-Steinberg error diffusion (FM). Αργό σε τεράστιες εικόνες αλλά δεν θέλει extra βιβλιοθήκες."""
    img = values.astype(np.float32).copy()
    h, w = img.shape
    out = np.zeros_like(img, dtype=bool)
    for y in range(h):
        row = img[y]
        nxt = img[y + 1] if y + 1 < h else None
        for x in range(w):
            old = row[x]
            new = 1.0 if old >= 0.5 else 0.0
            out[y, x] = new > 0
            err = old - new
            if x + 1 < w:
                row[x + 1] += err * 7 / 16
            if nxt is not None:
                if x > 0:
                    nxt[x - 1] += err * 3 / 16
                nxt[x] += err * 5 / 16
                if x + 1 < w:
                    nxt[x + 1] += err * 1 / 16
    return out


def compensate_dot_gain(a, gain_pct):
    """Η κουκκίδα «φουσκώνει» στο film/UV (dot gain): στο 50% τυπώνεται ~50%+gain.
    Μοντέλο: τυπωμένο = a + 4·G·a·(1-a). Λύνουμε για a ώστε το τυπωμένο να βγει όσο θέλουμε.
    Τα 0% και 100% δεν αλλάζουν, τα μεσαία λεπταίνουν."""
    G = min(max(gain_pct, 0.0), 24.0) / 100.0
    if G <= 0:
        return a
    disc = (1 + 4 * G) ** 2 - 16 * G * a
    return np.clip(((1 + 4 * G) - np.sqrt(np.maximum(disc, 0))) / (8 * G), 0, 1).astype(np.float32)


_BLUE_NOISE = {}


def blue_noise_tile(n=64, sigma=1.9, seed=7):
    """Πλακίδιο κατωφλίων «blue noise» (void-and-cluster, Ulichney): κουκκίδες μοιρασμένες ομοιόμορφα
    χωρίς μοτίβο και χωρίς moiré. Υπολογίζεται μία φορά (~1-2 s) και κρατιέται στη μνήμη."""
    if n in _BLUE_NOISE:
        return _BLUE_NOISE[n]
    rng = np.random.default_rng(seed)
    N = n * n
    yy, xx = np.meshgrid(np.arange(n), np.arange(n), indexing="ij")
    dy, dx = np.minimum(yy, n - yy), np.minimum(xx, n - xx)
    Gf = np.fft.rfft2(np.exp(-(dx ** 2 + dy ** 2) / (2 * sigma ** 2)))

    def energy(p):
        return np.fft.irfft2(np.fft.rfft2(p) * Gf, s=(n, n))

    pat = np.zeros((n, n))
    pat.flat[rng.choice(N, N // 10, replace=False)] = 1
    for _ in range(N):                                    # 1. «σφίξιμο» του αρχικού μοτίβου
        c = int(np.argmax(np.where(pat == 1, energy(pat), -np.inf)))
        pat.flat[c] = 0
        v = int(np.argmin(np.where(pat == 0, energy(pat), np.inf)))
        pat.flat[v] = 1
        if v == c:
            break
    rank = np.zeros(N, np.int64)
    k = int(pat.sum())
    p = pat.copy()
    for r in range(k - 1, -1, -1):                        # 2. αφαιρούμε από τα πιο «στριμωγμένα»
        c = int(np.argmax(np.where(p == 1, energy(p), -np.inf)))
        p.flat[c] = 0
        rank[c] = r
    p = pat.copy()
    for r in range(k, N):                                 # 3. γεμίζουμε τα μεγαλύτερα κενά
        v = int(np.argmin(np.where(p == 0, energy(p), np.inf)))
        p.flat[v] = 1
        rank[v] = r
    tile = ((rank.reshape(n, n) + 0.5) / N).astype(np.float32)
    _BLUE_NOISE[n] = tile
    return tile


def fm_threshold_map(h, w, cluster_px):
    """Stochastic (FM) κατώφλια με «συστάδες» μεγέθους ~cluster_px, ώστε κάθε κουκκίδα να είναι αρκετά μεγάλη
    για να πιάνει στο film (μονές κουκκίδες του 1 pixel θα έσβηναν)."""
    t = blue_noise_tile()
    n = t.shape[0]
    s = max(1, int(round(cluster_px)))
    if s > 1:
        pad = np.pad(t, 2, mode="wrap")                  # περιοδικό, χωρίς ραφές στο πλακάκι
        up = cv2.resize(pad, ((n + 4) * s, (n + 4) * s), interpolation=cv2.INTER_CUBIC)[2 * s:(n + 2) * s, 2 * s:(n + 2) * s]
        order = np.argsort(up.ravel(), kind="stable")    # ξανά ομοιόμορφη κατανομή → σωστές αποχρώσεις
        r = np.empty(order.size, np.float32)
        r[order] = (np.arange(order.size) + 0.5) / order.size
        t = r.reshape(up.shape)
    reps = (h // t.shape[0] + 1, w // t.shape[1] + 1)
    return np.tile(t, reps)[:h, :w]


def halftone_alpha(alpha, mode, dpi, lpi, angle, shape, solid_above, clear_below, wave_amp=0.35, wave_len=4.0,
                   dot_gain=0.0, cluster_px=1.0):
    h, w = alpha.shape
    solid = alpha >= solid_above                          # συμπαγές/διάφανο από το αρχικό alpha
    clear = alpha <= clear_below
    a = compensate_dot_gain(alpha, dot_gain) if dot_gain > 0 else alpha.copy()
    if dot_gain > 0:
        print(tr('  dot gain: {0:g}% → οι κουκκίδες λεπταίνουν (στο 50%: {1:.0f}%)', dot_gain, float(compensate_dot_gain(np.float32(0.5), dot_gain)) * 100))
    if mode == "fm":
        T = fm_threshold_map(h, w, cluster_px)
        dots = a > T
        print(tr('  halftone FM (blue noise, stochastic): κουκκίδες ~{0}px', max(1, round(cluster_px))))
    elif mode == "am":
        cell = dpi / lpi
        T = am_threshold_map(h, w, cell, angle, shape, wave_amp, wave_len)
        dots = a > T
        print(tr("  halftone AM: {0} LPI, {1}°, σχήμα '{2}', κελί {3:.1f}px", lpi, angle, shape, cell))
    elif mode == "bayer":
        dots = a > bayer_threshold_map(h, w)
        print("  halftone: Bayer ordered dither")
    elif mode == "fs":
        print(tr("  halftone: Floyd-Steinberg (μπορεί να πάρει λίγη ώρα...)"))
        dots = fs_dither(a)
    elif mode == "threshold":
        dots = a >= 0.5
        print(tr("  χωρίς halftone: απλό κατώφλι 50%"))
    else:
        raise ValueError(mode)
    return (dots | solid) & ~clear


def remove_small_specks(mask, min_px):
    if min_px <= 0:
        return mask
    lab, n = ndimage.label(mask)
    if n == 0:
        return mask
    sizes = ndimage.sum(mask, lab, index=np.arange(1, n + 1))
    keep = np.zeros(n + 1, bool)
    keep[1:] = sizes >= min_px
    removed = int((~keep[1:]).sum())
    print(tr('  καθάρισμα: αφαιρέθηκαν {0} κουκκίδες < {1}px', removed, min_px))
    return keep[lab]


# ----------------------------------------------------------------------------
# 5. Λευκό underbase / βερνίκι
# ----------------------------------------------------------------------------
def make_choked(mask, choke_px):
    if choke_px <= 0:
        return mask
    r = int(round(choke_px))
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
    return cv2.erode(mask.astype(np.uint8), k) > 0


def thin_protect(mask, choked, choke_px):
    """Λεπτές γραμμές/γράμματα (πιο λεπτά από ~2×choke) χάνουν ΟΛΟ το λευκό τους με το choke και
    βγαίνουν διάφανα. Εκεί κρατάμε λευκό μικρότερο μόνο κατά 1px (ή ολόκληρο αν είναι πολύ λεπτό)."""
    if choke_px < 1:
        return choked
    # «λεπτό» = πινελιά στενότερη από ~2×choke + 3px: εκεί το choke αφήνει 0-1px λευκό.
    # Το βρίσκουμε με opening: ό,τι δεν χωράει έναν δίσκο τέτοιας διαμέτρου.
    d = 2 * int(np.ceil(choke_px)) + 3
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (d, d))
    opened = cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_OPEN, k) > 0
    lost = mask & ~opened
    if not lost.any():
        return choked
    # dt = απόσταση από την άκρη, halfw ≈ μισό πάχος της πινελιάς γύρω από κάθε pixel.
    # Πινελιές έως ~3px (≈0.25mm @300dpi) κρατάνε ΟΛΟ το λευκό (αλλιώς δεν μένει τίποτα),
    # πιο χοντρές κρατάνε λευκό 1px μέσα από την άκρη.
    dt = cv2.distanceTransform(mask.astype(np.uint8), cv2.DIST_L2, 3)
    halfw = ndimage.maximum_filter(dt, size=5)
    thin_white = mask & ((dt > 1.0) | (halfw <= 1.6))
    near = cv2.dilate(lost.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    return choked | (thin_white & near)


def make_white(mask, choke_px, dots="shrink", cell_px=6.0, protect_thin=True):
    """Λευκό underbase.
    - Στα συμπαγή κομμάτια: κανονικό choke (για να μη φαίνεται λευκό περίγραμμα).
    - Στις περιοχές με halftone: κάθε κουκκίδα κρατάει το λευκό της (ελαφρώς μικρότερο),
      αλλιώς τα fades θα έβγαιναν διάφανα πάνω στο film.
    - Λεπτές γραμμές/μικρά γράμματα: κρατάνε λευκό (protect_thin), αλλιώς θα έβγαιναν διάφανα.
    dots: shrink = 1px μικρότερο, full = ίδιο με το χρώμα, none = καθόλου λευκό στις κουκκίδες"""
    choked = make_choked(mask, choke_px)
    if protect_thin:
        choked = thin_protect(mask, choked, choke_px)
    if dots == "none":
        return choked
    # πού υπάρχει «υφή» halftone: κενά ανάμεσα σε κουκκίδες μέσα στο περίγραμμα του σχεδίου
    r = max(2, int(np.ceil(cell_px)))
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
    m8 = mask.astype(np.uint8)
    holes = (cv2.morphologyEx(m8, cv2.MORPH_CLOSE, k) > 0) & ~mask
    textured = cv2.dilate(holes.astype(np.uint8), k) > 0
    if dots == "full":
        dotwhite = mask
    else:
        er1 = make_choked(mask, 1)
        lab, n = ndimage.label(mask)
        keep_whole = np.ones(n + 1, bool)
        keep_whole[np.unique(lab[er1])] = False        # όσες επιβιώνουν από 1px erosion -> μικραίνουν
        keep_whole[0] = False
        dotwhite = er1 | keep_whole[lab]               # πολύ μικρές κουκκίδες μένουν ολόκληρες
    return choked | (dotwhite & textured)


def _normalize_inside(d, mask, lo_p=3, hi_p=97):
    inside = d[mask]
    if inside.size:
        lo, hi = np.percentile(inside, [lo_p, hi_p])
        d = np.clip((d - lo) / max(hi - lo, 1e-6), 0, 1)
    return d


def check_thin(rgba, mask, dpi, solid_above, risky_mm=0.5, safe_mm=1.0, out_path=None):
    """Έλεγχος πριν την εκτύπωση (όπως προτείνουν οι οδηγοί DTF για γράμματα/γραμμές):
    βρίσκει συμπαγείς γραμμές πιο λεπτές από risky_mm (κόκκινο) και από safe_mm (πορτοκαλί).
    Οι περιοχές halftone δεν μετράνε (οι κουκκίδες είναι εσκεμμένα μικρές)."""
    solid = mask & (rgba[..., 3] >= solid_above)
    total = int(solid.sum())
    if total == 0:
        return

    def thinner_than(mm_):
        d = max(3, int(round(mm_to_px(mm_, dpi))) | 1)          # περιττή διάμετρος δίσκου
        k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (d, d))
        opened = cv2.morphologyEx(solid.astype(np.uint8), cv2.MORPH_OPEN, k) > 0
        return solid & ~opened

    risky = thinner_than(risky_mm)
    thin = thinner_than(safe_mm) & ~risky
    pr, pt = risky.sum() / total * 100, thin.sum() / total * 100
    msg = tr('  έλεγχος λεπτών γραμμών: < {0:g} mm: {1:.1f}%, {2:g}-{3:g} mm: {4:.1f}% του σχεδίου', risky_mm, pr, risky_mm, safe_mm, pt)
    if pr >= 0.5:
        msg += tr("  ⚠ υπάρχουν γραμμές/γράμματα που μπορεί να μη βγουν - δες _check_thin.png")
    print(msg)
    if out_path:
        a = rgba[..., 3:4]
        prev = rgba[..., :3] * a + (1 - a)                      # σχέδιο σε λευκό
        g = luminance(prev)[..., None] * 0.6 + 0.4               # ξεθωριασμένο γκρι
        out = np.repeat(g, 3, -1)
        out[~mask] = 1.0
        out[thin] = (1.0, 0.6, 0.0)
        out[risky] = (0.9, 0.0, 0.0)
        Image.fromarray((np.clip(out, 0, 1) * 255).astype(np.uint8), "RGB").save(out_path, dpi=(dpi, dpi))


def sticker_shape(mask, border_px, dpi):
    """Σχήμα αυτοκόλλητου: το σχέδιο «γεμάτο» (χωρίς τρύπες ανάμεσα στις κουκκίδες) και φουσκωμένο
    κατά border_px, με στρογγυλεμένες γωνίες. Όλο αυτό παίρνει λευκό -> λευκό περίγραμμα γύρω από το σχέδιο."""
    m8 = mask.astype(np.uint8)
    r = max(1, int(round(mm_to_px(0.8, dpi))))              # ενώνει κουκκίδες halftone/λεπτά κενά
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
    m8 = cv2.morphologyEx(m8, cv2.MORPH_CLOSE, k)
    m8 = ndimage.binary_fill_holes(m8).astype(np.uint8)
    b = max(1, int(round(border_px)))
    kb = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * b + 1, 2 * b + 1))
    m8 = cv2.dilate(m8, kb)
    sm = cv2.GaussianBlur(m8.astype(np.float32), (0, 0), max(b / 3.0, 1.0))   # λείο περίγραμμα
    return sm > 0.5


def make_depth(rgba, mask, dpi, depth_file=None, blur_mm=0.3, invert=False, gamma=1.0,
               source="bright", detail_mm=1.5, cut=0.0):
    """Χάρτης ύψους 0..1 για ανάγλυφο.
    source:
      bright = ανοιχτό = ψηλό (logo, «μεταλλικά»)      dark  = σκούρο = ψηλό
      detail = σηκώνονται οι λεπτομέρειες (πινελιές, μαλλιά, υφή) - το καλύτερο για φωτογραφίες
      edges  = σηκώνονται μόνο τα περιγράμματα (ανάγλυφο «σκίτσο»)
    Ή από αρχείο depth map (άσπρο = ψηλό).
    cut: ό,τι είναι κάτω από αυτό (0..1) μένει επίπεδο -> λιγότερο μελάνι (όπως το Depth Map Modifier)."""
    h, w = mask.shape
    if depth_file:
        d = np.asarray(Image.open(depth_file).convert("L")).astype(np.float32) / 255.0
        d = cv2.resize(d, (w, h), interpolation=cv2.INTER_AREA if d.shape[1] > w else cv2.INTER_CUBIC)
    else:
        lum = luminance(rgba[..., :3]).astype(np.float32)
        if source in ("bright", "dark"):
            d = _normalize_inside(lum, mask)
            if source == "dark":
                d = 1 - d
        elif source == "detail":
            # high-pass: πόσο πιο φωτεινό είναι κάθε σημείο από τη γειτονιά του
            sig = max(mm_to_px(detail_mm, dpi), 1.0)
            hp = lum - cv2.GaussianBlur(lum, (0, 0), sig)
            # μόνο τα «πάνω από τον μέσο όρο» σηκώνονται· ^0.6 ώστε να μη μένουν άδεια τα πάνω περάσματα
            d = _normalize_inside(hp, mask, 50, 97) ** 0.6
        elif source == "edges":
            sm = cv2.GaussianBlur(lum, (0, 0), max(mm_to_px(0.1, dpi), 0.5))
            gx = cv2.Sobel(sm, cv2.CV_32F, 1, 0, ksize=3)
            gy = cv2.Sobel(sm, cv2.CV_32F, 0, 1, ksize=3)
            d = _normalize_inside(np.hypot(gx, gy), mask, 60, 97) ** 0.6
        else:
            raise ValueError(source)
    if invert:
        d = 1 - d
    s = mm_to_px(blur_mm, dpi)
    if s > 0.3:
        d = cv2.GaussianBlur(d, (0, 0), s)
    d = np.clip(d, 0, 1)
    if not depth_file and source in ("detail", "edges"):
        # το blur χαμηλώνει τις λεπτές κορυφές: ξανα-τέντωμα ώστε το 0.5% ψηλότερο να φτάνει στο 100%
        inside = d[mask]
        if inside.size:
            d = np.clip(d / max(np.percentile(inside, 99.5), 1e-6), 0, 1)
    if cut > 0:
        d = np.clip((d - cut) / max(1 - cut, 1e-6), 0, 1)
    d = d ** gamma
    d[~mask] = 0
    return d


def relief_preview(rgb, mask, depth, dpi):
    """Προεπισκόπηση με «φως από πάνω-αριστερά» για να δεις το ανάγλυφο."""
    z = depth * mm_to_px(0.6, dpi)
    gy, gx = np.gradient(z)
    shade = np.clip(0.75 + (-gx - gy) * 0.35, 0.35, 1.4)[..., None]
    gloss = np.clip(depth[..., None] * 0.12, 0, 0.12)
    out = np.clip(rgb * shade + gloss, 0, 1)
    out[~mask] = 1.0
    return np.concatenate([out, np.ones(mask.shape + (1,), np.float32)], -1)


def mask_to_png(mask, path, dpi):
    """Μάσκα σαν ασπρόμαυρο PNG: ΜΑΥΡΟ = εκεί πάει μελάνι (όπως το θέλουν τα περισσότερα RIP για spot layer)."""
    img = np.where(mask, 0, 255).astype(np.uint8)
    Image.fromarray(img, "L").save(path, dpi=(dpi, dpi), optimize=True)


def preview_on(rgba, bg_rgb):
    a = rgba[..., 3:4]
    return np.concatenate([rgba[..., :3] * a + np.array(bg_rgb) * (1 - a), np.ones_like(a)], -1)


def checker(h, w, s=16):
    yy, xx = np.mgrid[0:h, 0:w]
    c = (((yy // s) + (xx // s)) % 2).astype(np.float32)
    g = 0.8 + 0.15 * c
    return np.stack([g, g, g], -1)


def resize_exact(rgba, w, h):
    """Premultiplied resize σε ακριβές μέγεθος (για την πίσω όψη, ώστε να ταιριάζει pixel-pixel)."""
    pm = rgba.copy()
    pm[..., :3] *= pm[..., 3:4]
    interp = cv2.INTER_LANCZOS4 if w > rgba.shape[1] else cv2.INTER_AREA
    pm = np.clip(cv2.resize(pm, (w, h), interpolation=interp), 0, 1)
    a = pm[..., 3:4]
    rgb = np.where(a > 1e-4, pm[..., :3] / np.maximum(a, 1e-4), 0)
    return np.concatenate([np.clip(rgb, 0, 1), a], -1)


# ----------------------------------------------------------------------------
# Spread, περίγραμμα κοπής, έλεγχος πριν την εκτύπωση
# ----------------------------------------------------------------------------
def spread_color(rgb, mask, alpha, solid_above, px):
    """Το χρώμα «ξεχειλίζει» px έξω από τις συμπαγείς άκρες (το λευκό μένει στη θέση του).
    Μια μικρή μετατόπιση film/κεφαλής δεν δείχνει τότε λευκή γραμμή. Οι κουκκίδες halftone δεν πειράζονται.
    Κάθε νέο pixel παίρνει το μέσο χρώμα των γειτόνων του (βήμα-βήμα, 1px τη φορά)."""
    r = int(round(px))
    if r < 1:
        return rgb, mask
    solid = mask & (alpha >= solid_above)
    cur = solid.copy()
    out = rgb.copy()
    k = np.ones((3, 3), np.uint8)
    for _ in range(r):
        ring = (cv2.dilate(cur.astype(np.uint8), k) > 0) & ~cur
        ring &= ~mask                                   # μόνο έξω από το σχέδιο
        if not ring.any():
            break
        w = cur.astype(np.float32)
        cnt = cv2.blur(w, (3, 3))
        for c in range(3):
            s = cv2.blur(out[..., c] * w, (3, 3))
            out[..., c] = np.where(ring, s / np.maximum(cnt, 1e-6), out[..., c])
        cur |= ring
    grow = cur & ~mask
    return out, mask | grow


def cut_contour(shape_mask, dpi, offset_mm=0.0, min_mm=2.0):
    """Γραμμή κοπής (πολύγωνα σε pixels) γύρω από το σχήμα. offset_mm: + έξω, - μέσα.
    Κομμάτια μικρότερα από min_mm × min_mm αγνοούνται (ψίχουλα)."""
    m = shape_mask.astype(np.uint8)
    off = mm_to_px(offset_mm, dpi)
    r = int(round(abs(off)))
    if r >= 1:
        k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
        m = cv2.dilate(m, k) if off > 0 else cv2.erode(m, k)
    cnts, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    eps = max(0.5, mm_to_px(0.05, dpi))
    min_area = mm_to_px(min_mm, dpi) ** 2
    paths = []
    for c in cnts:
        if cv2.contourArea(c) < min_area:
            continue
        a = cv2.approxPolyDP(c, eps, True)[:, 0, :]
        if len(a) >= 3:
            paths.append(a.astype(np.float32))
    return paths


def draw_cut(arr, paths, dpi):
    """Ζωγραφίζει τη γραμμή κοπής (ματζέντα) σε μια εικόνα προεπισκόπησης (float RGBA 0..1)."""
    if not paths:
        return arr
    rgb = np.ascontiguousarray((np.clip(arr[..., :3], 0, 1) * 255).astype(np.uint8))
    t = max(1, int(round(dpi / 150)))
    cv2.polylines(rgb, [p.astype(np.int32).reshape(-1, 1, 2) for p in paths], True, (230, 0, 140), t, cv2.LINE_AA)
    out = arr.copy()
    out[..., :3] = rgb.astype(np.float32) / 255.0
    return out


def preflight(path, width_cm=None, height_cm=None, dpi=300, remove_bg=None, max_cm=None, need_transparent=False):
    """Γρήγορος έλεγχος ΠΡΙΝ την επεξεργασία. Επιστρέφει λίστα (επίπεδο, μήνυμα), επίπεδο = "warn" ή "info".
    max_cm: (πλάτος, ύψος) του μηχανήματος σε cm (ύψος None = ρολό χωρίς όριο μήκους)."""
    from PIL import ImageOps
    issues = []
    try:
        im = Image.open(path)
        im = ImageOps.exif_transpose(im)
    except (OSError, ValueError) as ex:
        return [("warn", tr('δεν ανοίγει ({0})', ex))]
    w0, h0 = im.size
    if width_cm:
        wcm, hcm = width_cm, width_cm * h0 / w0
    elif height_cm:
        hcm, wcm = height_cm, height_cm * w0 / h0
    else:
        wcm, hcm = w0 / dpi * 2.54, h0 / dpi * 2.54
    eff = w0 / (wcm / 2.54)
    if eff < 150:
        issues.append(("warn", tr('χαμηλή ανάλυση: {0:.0f} DPI στα {1:.1f} cm (θα φαίνεται θολό/σκαλωτό). Ζήτα μεγαλύτερο αρχείο ή μίκρυνε το μέγεθος (≥ 200 DPI: έως {2:.1f} cm)', eff, wcm, w0 / 200 * 2.54)))
    elif eff < 200:
        issues.append(("info", tr('μέτρια ανάλυση: {0:.0f} DPI στα {1:.1f} cm (καλό ≥ 200-300)', eff, wcm)))
    if max_cm:
        mw, mh = max_cm
        fits = (wcm <= mw and (mh is None or hcm <= mh)) or (hcm <= mw and (mh is None or wcm <= mh))
        if not fits:
            lim = tr('{0:g} cm πλάτος', mw) if mh is None else f"{mw:g} × {mh:g} cm"
            issues.append(("warn", tr('μέγεθος {0:.1f} × {1:.1f} cm: δεν χωράει στο μηχάνημα ({2})', wcm, hcm, lim)))
    if im.mode == "CMYK":
        issues.append(("warn", tr("το αρχείο είναι CMYK: η μετατροπή σε RGB μπορεί να αλλάξει τα χρώματα. "
                               "Καλύτερα αποθήκευσέ το ως RGB (PNG) από το πρόγραμμα σχεδίασης")))
    if need_transparent and not remove_bg:
        has_alpha = im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info)
        opaque = True
        if has_alpha:
            a = np.asarray(im.convert("RGBA"))[..., 3]
            opaque = a.min() > 250
        if opaque:
            issues.append(("warn", tr("η εικόνα δεν έχει διάφανο φόντο και η «Αφαίρεση φόντου» είναι «Όχι»: "
                                   "θα τυπωθεί ΟΛΟ το ορθογώνιο (με λευκό από κάτω)")))
    if min(w0, h0) < 300:
        issues.append(("info", tr('πολύ μικρό αρχείο ({0}×{1} pixels)', w0, h0)))
    return issues


def prepare_layer(path, args, size=None):
    """Φόρτωση → φόντο → μέγεθος → knockout → halftone → καθάρισμα. Επιστρέφει (rgba, mask, min_area)."""
    rgba = load_rgba(path)
    if args.remove_bg:
        rgba = remove_background(rgba, args.remove_bg, args.bg_tol, args.bg_method, args.c2a_opaque)
    if size is None:
        # υψηλά DPI (600/720) = πιο στρογγυλές κουκκίδες, αλλά πολλά pixels: όριο ~35 MP για τη μνήμη
        h0, w0 = rgba.shape[:2]
        if args.width_cm:
            tw = args.width_cm / 2.54 * args.dpi
            th = tw * h0 / w0
        elif args.height_cm:
            th = args.height_cm / 2.54 * args.dpi
            tw = th * w0 / h0
        else:
            tw, th = w0, h0
        if tw * th > 35e6 and args.dpi > 300:
            new_dpi = max(300, int(args.dpi * (35e6 / (tw * th)) ** 0.5))
            print(tr('  ⚠ {0} DPI σε αυτό το μέγεθος = {1:.0f} MP (βαρύ) → χρησιμοποιώ {2} DPI', args.dpi, tw * th / 1e6, new_dpi))
            args.dpi = new_dpi
        rgba = resize_to_print(rgba, args.width_cm, args.height_cm, args.dpi)
    else:
        w, h = size
        ar_src, ar_dst = rgba.shape[1] / rgba.shape[0], w / h
        if abs(ar_src / ar_dst - 1) > 0.02:
            print(tr('  ⚠ η πίσω εικόνα έχει άλλες αναλογίες ({0:.2f} αντί {1:.2f}) - θα τεντωθεί', ar_src, ar_dst))
        rgba = resize_exact(rgba, w, h)
    if args.knockout:
        rgba = knockout(rgba, args.knockout, args.ko_start, args.ko_end)
        print(f"  knockout: {args.knockout}")
    min_d_px = mm_to_px(args.min_dot_mm, args.dpi)
    mask = halftone_alpha(rgba[..., 3], args.mode, args.dpi, args.lpi, args.angle,
                          args.shape, args.solid_above, args.clear_below, args.wave_amp, args.wave_len,
                          args.dot_gain, max(1.0, min_d_px * 1.15))
    min_area = int(np.pi * (min_d_px / 2) ** 2)
    mask = remove_small_specks(mask, min_area)
    return rgba, mask, min_area


# ----------------------------------------------------------------------------
def build_parser():
    p = argparse.ArgumentParser(description=tr("Halftone για DTF / UV DTF"))
    p.add_argument("input")
    p.add_argument("-o", "--outdir", default=None, help=tr("φάκελος εξόδου (default: δίπλα στο αρχείο)"))
    p.add_argument("--dpi", type=int, default=300)
    p.add_argument("--width-cm", type=float, help=tr("τελικό πλάτος εκτύπωσης σε cm"))
    p.add_argument("--height-cm", type=float, help=tr("τελικό ύψος εκτύπωσης σε cm"))
    p.add_argument("--remove-bg", default=None,
                   help=tr("auto | white | black | #rrggbb - αφαιρεί μονόχρωμο φόντο από τις άκρες"))
    p.add_argument("--bg-tol", type=float, default=0.12, help=tr("ανοχή χρώματος φόντου (0.05-0.3)"))
    p.add_argument("--bg-method", choices=["c2a", "cut"], default="c2a",
                   help=tr("c2a = τα fades/σκιές προς το φόντο γίνονται διαφάνεια -> κουκκίδες (προτείνεται), "
                        "cut = απλό κόψιμο του φόντου"))
    p.add_argument("--c2a-opaque", type=float, default=0.85,
                   help=tr("color-to-alpha: χρώματα με κάλυψη πάνω από αυτό θεωρούνται συμπαγή (0.7-0.95). "
                        "Αν «τρώει» σκούρα σημεία του σχεδίου, κατέβασέ το"))
    p.add_argument("--knockout", choices=["black", "white"], help=tr("το χρώμα του υφάσματος γίνεται διάφανο"))
    p.add_argument("--ko-start", type=float, default=0.08, help=tr("knockout: από εδώ και κάτω 100%% διάφανο"))
    p.add_argument("--ko-end", type=float, default=0.35, help=tr("knockout: από εδώ και πάνω 100%% συμπαγές"))
    p.add_argument("--mode", choices=["am", "fm", "fs", "bayer", "threshold"], default="am",
                   help=tr("am = κλασικές κουκκίδες (προτείνεται), fm = stochastic blue noise (φωτογραφίες, χωρίς moiré), "
                        "fs/bayer = dithering"))
    p.add_argument("--dot-gain", type=float, default=0,
                   help=tr("αντιστάθμιση «φουσκώματος» κουκκίδας σε %% στο 50%% (π.χ. 10-15). 0 = καμία"))
    p.add_argument("--lpi", type=float, default=None,
                   help=tr("γραμμές/ίντσα (DTF ρούχα 25-45, UV DTF 45-65). Default 35, με --uv 55"))
    p.add_argument("--angle", type=float, default=22.5)
    p.add_argument("--shape", choices=["round", "square", "diamond", "line", "cross", "wave", "crosswave"],
                   default="round", help=tr("round/square/diamond = κουκκίδες, line = γραμμές, cross = σταυρωτές, "
                                         "wave = κυματιστές γραμμές, crosswave = σταυρωτά κύματα"))
    p.add_argument("--wave-amp", type=float, default=0.35, help=tr("wave/crosswave: πλάτος κύματος σε κελιά"))
    p.add_argument("--wave-len", type=float, default=4.0, help=tr("wave/crosswave: μήκος κύματος σε κελιά"))
    p.add_argument("--solid-above", type=float, default=0.92, help=tr("alpha πάνω από αυτό μένει συμπαγές"))
    p.add_argument("--clear-below", type=float, default=0.06, help=tr("alpha κάτω από αυτό σβήνει"))
    p.add_argument("--min-dot-mm", type=float, default=None,
                   help=tr("κουκκίδες μικρότερες από αυτή τη διάμετρο σβήνονται (DTF ~0.25-0.35, UV DTF ~0.2). "
                        "Default 0.25, με --uv 0.2"))
    p.add_argument("--choke-mm", type=float, default=0.15, help=tr("πόσο μικραίνει το λευκό underbase"))
    p.add_argument("--no-protect-thin", action="store_true",
                   help=tr("να ΜΗΝ κρατάει λευκό κάτω από πολύ λεπτές γραμμές (τις σβήνει το choke)"))
    p.add_argument("--thin-mm", type=float, nargs=2, default=[0.5, 1.0], metavar=("RISKY", "SAFE"),
                   help=tr("όρια για τον έλεγχο λεπτών γραμμών σε mm (default 0.5 1.0)"))
    p.add_argument("--white-dots", choices=["shrink", "full", "none"], default="shrink",
                   help=tr("λευκό κάτω από τις κουκκίδες halftone: shrink (1px μικρότερο), full, none"))
    p.add_argument("--border-mm", type=float, default=0,
                   help=tr("λευκό περίγραμμα αυτοκόλλητου σε mm (προτείνεται 3-5). Όλο το σχήμα γεμίζει λευκό"))
    p.add_argument("--white-tint", type=float, default=100,
                   help=tr("ένταση λευκού underbase %% (DTF: 100 σκούρο ύφασμα, ~70 ανοιχτό, ~50 λευκό ύφασμα)"))
    p.add_argument("--spread-mm", type=float, default=0,
                   help=tr("το χρώμα βγαίνει τόσο έξω από τις συμπαγείς άκρες (το λευκό μένει): κρύβει λευκή "
                        "γραμμή από μετατόπιση. 0.1-0.2 mm"))
    p.add_argument("--cut-contour", action="store_true",
                   help=tr("γραμμή κοπής γύρω από το σχέδιο/αυτοκόλλητο (spot CutContour, για plotter/Flexi Cut)"))
    p.add_argument("--cut-offset-mm", type=float, default=0,
                   help=tr("απόσταση γραμμής κοπής: 0 = στην άκρη, - = μέσα, + = έξω"))
    p.add_argument("--cut-name", default="CutContour", help=tr("όνομα spot για τη γραμμή κοπής"))
    p.add_argument("--max-cm", type=float, nargs=2, default=None, metavar=("W", "H"),
                   help=tr("μέγιστο μέγεθος μηχανήματος για τον έλεγχο (H=0: ρολό χωρίς όριο)"))
    p.add_argument("--white-passes", type=int, default=1,
                   help=tr("πόσες φορές τυπώνεται το λευκό underbase (2-3 = πιο αδιαφανές). "
                        "Τα επιπλέον μπαίνουν σε σελίδες ΠΡΙΝ το χρώμα"))
    d2 = p.add_argument_group(tr("Διπλής όψης (για διάφανα: γυαλί, ακρυλικό, βιτρίνες)"))
    d2.add_argument("--double-sided", action="store_true",
                    help=tr("χρώμα πίσω όψης (καθρεφτισμένο) → λευκό → χρώμα μπροστά → βερνίκι"))
    d2.add_argument("--back-image", help=tr("διαφορετική εικόνα για την πίσω όψη (default: η ίδια)"))
    p.add_argument("--uv", action="store_true", help=tr("UV DTF: βγάζει και μάσκα βερνικιού, πιο ψιλά defaults"))
    g = p.add_argument_group(tr("PDF για Flexi (λευκό & βερνίκι ως spot overprint)"))
    g.add_argument("--no-pdf", action="store_true", help=tr("να μη βγει PDF"))
    g.add_argument("--format", choices=["pdf", "ai", "both", "eps", "pdf+eps"], default="pdf",
                   help=tr("pdf = .pdf, ai = .ai για Illustrator / RIP που ανοίγουν AI (PDF-compatible AI, όπως τα σημερινά "
                        "αρχεία του Illustrator), both = PDF + AI, eps = EPS (PostScript 3, για RIP που θέλουν EPS· "
                        "μία σελίδα ανά αρχείο), pdf+eps = και τα δύο"))
    g.add_argument("--keep", choices=["pdf", "previews", "all"], default="pdf",
                   help=tr("pdf = ΜΟΝΟ το PDF (δίπλα στην εικόνα ή στο -o), previews = + εικόνες προεπισκόπησης "
                        "σε φάκελο <όνομα>_dtf, all = + μάσκες λευκού/βερνικιού/περασμάτων (PNG για άλλα RIP). "
                        "Ό,τι δεν κρατιέται πάει στον προσωρινό φάκελο των Windows"))
    g.add_argument("--white-name", default="White", help=tr("όνομα spot για το λευκό (όπως στο Flexi)"))
    g.add_argument("--varnish-name", default="RDG_GLOSS",
                   help=tr("όνομα spot για το βερνίκι, όπως στο Flexi (στο PDF του Grando: RDG_GLOSS)"))
    g.add_argument("--varnish-tint", type=float, default=100,
                   help=tr("απόχρωση βερνικιού σε %% (π.χ. 50 = ενδιάμεση/ημι-γυαλάδα)"))
    g.add_argument("--varnish", action="store_true", help=tr("βάλε βερνίκι και χωρίς --uv"))
    g.add_argument("--no-white", action="store_true", help=tr("χωρίς λευκό (π.χ. σε λευκή επιφάνεια)"))
    g.add_argument("--layout", choices=["single", "pages", "files"], default="single",
                   help=tr("single = ΜΙΑ σελίδα με layers (Color + λευκό + βερνίκι), όπως ένα PDF από CorelDRAW: "
                        "τα περάσματα/ύψος τα κάνει το Flexi (ανάγλυφο = απόχρωση του spot). "
                        "pages = μία σελίδα ανά πέρασμα (χρειάζεται για διπλή όψη), "
                        "files = ξεχωριστό PDF ανά πέρασμα, για το «Create layer job» του Flexi 21+"))
    g.add_argument("--varnish-page", choices=["same", "separate"], default=None,
                   help=tr("same = βερνίκι στην ίδια σελίδα με το χρώμα, separate = σε δική του σελίδα μετά "
                        "(όταν χρώμα και βερνίκι βγαίνουν από την ΙΔΙΑ κεφαλή, ώστε να στεγνώσει πρώτα το χρώμα). "
                        "Default: separate με --emboss, αλλιώς same"))
    e = p.add_argument_group(tr("Ανάγλυφο βερνίκι (3D texture)"))
    e.add_argument("--emboss", choices=["tint", "passes", "both"],
                   help=tr("tint = ένα κανάλι βερνικιού με απόχρωση ανάλογη του ύψους, "
                        "passes = μία σελίδα PDF ανά πέρασμα, both = και τα δύο"))
    e.add_argument("--emboss-levels", type=int, default=4, help=tr("πόσα περάσματα/επίπεδα ύψους"))
    e.add_argument("--emboss-height-mm", type=float, default=None,
                   help=tr("μέγιστο ύψος σε mm: τα περάσματα βγαίνουν αυτόματα = ύψος / --layer-um "
                        "(αντί για --emboss-levels). Πάνω από ~1.5 mm υπάρχει κίνδυνος ραγίσματος"))
    e.add_argument("--depth-map", help=tr("δικός σου χάρτης ύψους (γκρι PNG, άσπρο = ψηλό)"))
    e.add_argument("--emboss-base", type=float, default=20,
                   help=tr("ελάχιστο βερνίκι %% σε όλο το σχέδιο (το «πάτωμα» του ανάγλυφου)"))
    e.add_argument("--emboss-blur-mm", type=float, default=0.3, help=tr("εξομάλυνση του χάρτη ύψους"))
    e.add_argument("--emboss-gamma", type=float, default=1.0, help=tr(">1 = μόνο τα πιο φωτεινά σηκώνονται"))
    e.add_argument("--emboss-invert", action="store_true", help=tr("αντιστρέφει τον χάρτη ύψους"))
    e.add_argument("--emboss-from", choices=["bright", "dark", "detail", "edges"], default="bright",
                   help=tr("bright = ανοιχτό ψηλό, dark = σκούρο ψηλό, detail = λεπτομέρειες/υφή (φωτογραφίες), "
                        "edges = μόνο περιγράμματα"))
    e.add_argument("--emboss-detail-mm", type=float, default=1.5,
                   help=tr("detail: μέγεθος λεπτομέρειας που σηκώνεται (μικρό = ψιλή υφή, μεγάλο = όγκοι)"))
    e.add_argument("--emboss-cut", type=float, default=0,
                   help=tr("%% ύψους κάτω από το οποίο μένει επίπεδο (π.χ. 15) - γλιτώνει μελάνι"))
    e.add_argument("--emboss-ink", choices=["varnish", "white"], default="varnish",
                   help=tr("varnish = διάφανο ανάγλυφο ΠΑΝΩ από το χρώμα, "
                        "white = ανάγλυφο από λευκό ΚΑΤΩ από το χρώμα (το χρώμα τυπώνεται πάνω του)"))
    e.add_argument("--emboss-slope-mm", type=float, default=0,
                   help=tr("κάθε ψηλότερο πέρασμα μικραίνει τόσο -> ομαλές πλαγιές αντί για «σκαλοπάτια»"))
    e.add_argument("--emboss-seal", action="store_true",
                   help=tr("τελευταία σελίδα: ένα πέρασμα βερνικιού σε όλο το σχέδιο για λείο/γυαλιστερό φινίρισμα"))
    e.add_argument("--layer-um", type=float, default=20,
                   help=tr("πάχος ενός περάσματος σε μm (μόνο για την εκτίμηση ύψους - μέτρησέ το στον εκτυπωτή σου)"))
    return p


def run(args):
    """Κάνει όλη τη δουλειά για μία εικόνα. Επιστρέφει dict με τα βασικά αρχεία εξόδου.
    Τα μηνύματα βγαίνουν με print() (η εφαρμογή τα «πιάνει» για το παράθυρο καταγραφής)."""
    # πιο λεπτές ρυθμίσεις για αυτοκόλλητα αν ο χρήστης δεν έδωσε δικές του
    if args.lpi is None:
        args.lpi = 55 if args.uv else 35
    if args.min_dot_mm is None:
        args.min_dot_mm = 0.2 if args.uv else 0.25
    if args.lpi <= 0 or args.dpi <= 0:
        raise UserError(tr("Τα LPI και DPI πρέπει να είναι θετικά"))
    if not os.path.isfile(args.input):
        raise UserError(tr('Δεν βρέθηκε το αρχείο: {0}', args.input))
    if args.back_image and not os.path.isfile(args.back_image):
        raise UserError(tr('Δεν βρέθηκε η πίσω εικόνα: {0}', args.back_image))
    if args.depth_map and not os.path.isfile(args.depth_map):
        raise UserError(tr('Δεν βρέθηκε ο χάρτης ύψους: {0}', args.depth_map))
    # ονόματα spot: κενά στην αρχή/τέλος = το Flexi «σιωπηλά» δεν αναγνωρίζει το spot (Signs101)
    for attr, what in (("white_name", tr("λευκού")), ("varnish_name", tr("βερνικιού"))):
        val = getattr(args, attr) or ""
        if val != val.strip():
            print(tr("  ⚠ το όνομα spot {0} '{1}' είχε κενά στην αρχή/τέλος - αφαιρέθηκαν", what, val))
            setattr(args, attr, val.strip())
        if not getattr(args, attr):
            raise UserError(tr('Το όνομα spot {0} είναι κενό', what))
        if " " in getattr(args, attr):
            print(tr("  ⚠ το όνομα spot {0} '{1}' έχει κενό μέσα: πρέπει να είναι ΑΚΡΙΒΩΣ ίδιο με του Flexi, αλλιώς αντιστοίχισέ το με «Use Printer Spot Colors»", what, getattr(args, attr)))
    if not 5 <= args.white_tint <= 100:
        raise UserError(tr("Η ένταση λευκού πρέπει να είναι 5-100%"))
    if args.white_name == args.varnish_name:
        raise UserError(tr("Λευκό και βερνίκι δεν μπορούν να έχουν το ίδιο όνομα spot"))
    if args.emboss_height_mm is not None:
        if args.emboss_height_mm <= 0 or args.layer_um <= 0:
            raise UserError(tr("Το μέγιστο ύψος και το πάχος περάσματος πρέπει να είναι θετικά"))
        args.emboss_levels = max(1, int(round(args.emboss_height_mm * 1000 / args.layer_um)))
        print(tr('  ύψος {0:g} mm / {1:g} µm ανά πέρασμα → {2} περάσματα', args.emboss_height_mm, args.layer_um, args.emboss_levels))
        if args.emboss_height_mm > 1.5:
            print(tr("  ⚠ πάνω από ~1.5 mm το ανάγλυφο κινδυνεύει να ραγίσει/ξεκολλήσει και να ακουμπήσει η κεφαλή"))
    if args.double_sided and args.emboss:
        raise UserError(tr("Η διπλή όψη δεν συνδυάζεται με ανάγλυφο"))
    if args.double_sided and args.no_white:
        raise UserError(tr("Η διπλή όψη χρειάζεται λευκό (χωρίζει τις δύο όψεις)"))
    if args.emboss_ink == "white" and args.emboss and args.emboss != "passes":
        raise UserError(tr("Λευκό ανάγλυφο δουλεύει μόνο με τρόπο «passes»"))
    result = {}

    base = os.path.splitext(os.path.basename(args.input))[0]
    in_dir = os.path.dirname(os.path.abspath(args.input))
    if args.outdir:
        outdir = args.outdir
    elif args.keep == "pdf" and args.layout != "files":
        outdir = in_dir                               # μόνο ένα PDF: δίπλα στην εικόνα, χωρίς νέο φάκελο
    else:
        outdir = os.path.join(in_dir, base + "_dtf")
    tmpdir = os.path.join(tempfile.gettempdir(), "DTF_Studio", base)

    def aux(name):
        """Διαδρομή για βοηθητικό αρχείο (PNG). Κρατιέται στο outdir μόνο αν το ζήτησε ο χρήστης (--keep)."""
        is_prev = name.startswith(("preview_", "print.png", "check_thin"))
        if args.keep == "all" or (args.keep == "previews" and is_prev):
            return os.path.join(outdir, f"{base}_{name}")
        os.makedirs(tmpdir, exist_ok=True)
        return os.path.join(tmpdir, f"{base}_{name}")
    os.makedirs(outdir, exist_ok=True)

    print(f"► {args.input}")
    mx = None
    if args.max_cm:
        mx = (args.max_cm[0], args.max_cm[1] or None)
    for lvl, msg in preflight(args.input, args.width_cm, args.height_cm, args.dpi, args.remove_bg, mx):
        print(tr('  {0} προέλεγχος: {1}', '⚠' if lvl == 'warn' else 'ℹ', msg))
    rgba, mask, min_area = prepare_layer(args.input, args)
    check_thin(rgba, mask, args.dpi, args.solid_above, args.thin_mm[0], args.thin_mm[1],
               aux(f"check_thin.png"))

    mask_c = mask                                  # πού τυπώνεται χρώμα (με spread λίγο πιο έξω)
    rgb_c = rgba[..., :3]
    if args.spread_mm > 0:
        rgb_c, mask_c = spread_color(rgb_c, mask, rgba[..., 3], args.solid_above, mm_to_px(args.spread_mm, args.dpi))
        print(tr('  spread: το χρώμα βγαίνει {0:g} mm έξω από τις συμπαγείς άκρες (το λευκό μένει)', args.spread_mm))
    final = np.concatenate([rgb_c, mask_c[..., None].astype(np.float32)], -1)
    final[~mask_c, :3] = 0

    out_png = aux(f"print.png")
    save_rgba(final, out_png, args.dpi)

    choke_px = mm_to_px(args.choke_mm, args.dpi)
    if args.mode == "am":
        cell_px = args.dpi / args.lpi
    elif args.mode == "fm":
        cell_px = max(3.0, mm_to_px(args.min_dot_mm, args.dpi) * 2)
    else:
        cell_px = 3.0
    white = make_white(mask, choke_px, args.white_dots, cell_px, not args.no_protect_thin)
    mask_to_png(white, aux(f"white_underbase.png"), args.dpi)
    print(tr('  λευκό underbase: choke {0}mm = {1:.1f}px', args.choke_mm, choke_px)
          + (tr(', ένταση {0:g}%', args.white_tint) if args.white_tint < 100 else ""))

    vmask = mask                                   # πού πάει βερνίκι
    shape = None
    if args.border_mm > 0:
        shape = sticker_shape(mask, mm_to_px(args.border_mm, args.dpi), args.dpi)
        white = shape                              # λευκό σε όλο το αυτοκόλλητο (σχέδιο + περίγραμμα)
        vmask = shape                              # το βερνίκι προστατεύει και το περίγραμμα
        mask_to_png(white, aux(f"white_underbase.png"), args.dpi)
        print(tr('  περίγραμμα αυτοκόλλητου: {0:g} mm λευκό', args.border_mm))
    back_preview = None
    if args.double_sided:
        if args.emboss:
            raise UserError(tr("--double-sided δεν συνδυάζεται με --emboss"))
        if args.no_white:
            raise UserError(tr("--double-sided χρειάζεται λευκό (χωρίζει τις δύο όψεις)"))
        h0, w0 = mask.shape
        if args.back_image:
            print(tr('  πίσω όψη: {0}', args.back_image))
            b_rgba, b_mask, _ = prepare_layer(args.back_image, args, size=(w0, h0))
        else:
            b_rgba, b_mask = rgba, mask
        b_rgb = b_rgba[..., :3].copy()
        b_rgb[~b_mask] = 0
        back_preview = np.concatenate([b_rgb, b_mask[..., None].astype(np.float32)], -1)
        # η πίσω όψη φαίνεται ΜΕΣΑ από το διάφανο -> τυπώνεται καθρεφτισμένη (οριζόντια)
        b_rgb_m, b_mask_m = b_rgb[:, ::-1].copy(), b_mask[:, ::-1].copy()
        union = mask | b_mask_m
        # λευκό «τείχος» ανάμεσα στις δύο όψεις: καλύπτει και τις δύο, με choke για να μη φαίνεται
        blocker = shape if shape is not None else make_white(union, choke_px, args.white_dots, cell_px,
                                                             not args.no_protect_thin)
        mask_to_png(blocker, aux(f"white_blocker.png"), args.dpi)
        save_rgba(preview_on(back_preview, (1, 1, 1)),
                  aux(f"preview_back.png"), args.dpi)
        n_w = max(1, args.white_passes)
        pre_pages_ds = [{"label": "Color back (mirrored)", "rgb": b_rgb_m, "mask": b_mask_m}]
        pre_pages_ds += [(f"{args.white_name} blocker {k}", blocker.copy(), args.white_name)
                         for k in range(1, n_w + 1)]
        if shape is None:
            vmask = union
        white = None                               # δεν μπαίνει λευκό στη σελίδα του μπροστινού χρώματος
        print(tr('  διπλής όψης: πίσω χρώμα (καθρέφτης) → {0}× λευκό → μπροστά χρώμα', n_w))
    white_full = white

    cut_paths = None
    if args.cut_contour:
        base_shape = shape if shape is not None else sticker_shape(mask, 1, args.dpi)
        cut_paths = cut_contour(base_shape, args.dpi, args.cut_offset_mm)
        if cut_paths:
            print(tr('  γραμμή κοπής: {0} περίγραμμα(τα), spot «{1}», απόσταση {2:+g} mm', len(cut_paths), args.cut_name, args.cut_offset_mm))
        else:
            print(tr("  ⚠ γραμμή κοπής: δεν βρέθηκε σχήμα για κόψιμο"))

    use_varnish = args.uv or args.varnish
    if use_varnish:
        mask_to_png(vmask, aux(f"varnish.png"), args.dpi)
        print(tr("  UV DTF: μάσκα βερνικιού (varnish) = ίδιο σχήμα με το χρώμα"))

    varnish_gray, extra_pages, pre_pages = None, [], []
    if args.double_sided:
        pre_pages = pre_pages_ds
    white_ink = args.emboss_ink == "white"
    if args.emboss:
        if white_ink and args.emboss != "passes":
            raise UserError(tr("--emboss-ink white δουλεύει μόνο με --emboss passes"))
        # passes: το βερνίκι είναι ΜΟΝΟ στις σελίδες περασμάτων (το πέρασμα 1 είναι ήδη η βάση),
        # αλλιώς η σελ.1 θα έβαζε δεύτερη φορά βερνίκι σε όλο το σχέδιο.
        # Με λευκό ανάγλυφο κρατάμε το κανονικό βερνίκι (αν ζητήθηκε) πάνω από το χρώμα.
        if not white_ink:
            use_varnish = args.emboss != "passes"
        depth = make_depth(rgba, mask, args.dpi, args.depth_map, args.emboss_blur_mm,
                           args.emboss_invert, args.emboss_gamma, args.emboss_from,
                           args.emboss_detail_mm, np.clip(args.emboss_cut / 100.0, 0, 0.95))
        base_t = np.clip(args.emboss_base / 100.0, 0, 1)
        n = max(1, args.emboss_levels)
        q = np.ceil(depth * n) / n                       # κβάντιση σε N επίπεδα
        tint = np.where(mask, base_t + (1 - base_t) * q, 0).astype(np.float32)
        Image.fromarray((255 - tint * 255).astype(np.uint8), "L").save(
            aux(f"varnish_relief.png"), dpi=(args.dpi, args.dpi))
        if args.emboss in ("tint", "both"):
            varnish_gray = tint
        if args.emboss in ("passes", "both"):
            ink = args.white_name if white_ink else args.varnish_name
            tag = "white" if white_ink else "varnish"
            # λευκό κάτω από το χρώμα: choke όπως το underbase, για να μη φαίνεται λευκό περίγραμμα
            base_mask = (shape if shape is not None else make_choked(mask, choke_px)) if white_ink else mask
            slope_px = mm_to_px(args.emboss_slope_mm, args.dpi)
            total_px = max(int(base_mask.sum()), 1)        # 100% = όλο το 1ο πέρασμα
            px_cm2 = (2.54 / args.dpi) ** 2
            cover = []
            for k in range(1, n + 1):
                m = base_mask & (depth > (k - 1) / n + 1e-6) if k > 1 else base_mask.copy()
                if slope_px > 0 and k > 1:
                    m = make_choked(m, slope_px * (k - 1))
                m = remove_small_specks(m, max(4, min_area))
                mask_to_png(m, aux(f"{tag}_pass{k}.png"), args.dpi)
                (pre_pages if white_ink else extra_pages).append((f"{ink} pass {k}", m, ink))
                cover.append(m.sum())
            # εκτίμηση ύψους/μελανιού (όπως δείχνουν τα RIP με 2.5D)
            print(tr('  ανάγλυφο ({0}): μέγιστο ύψος ≈ {1:.2f} mm ({2} × {3:g} µm), επιφάνεια μελανιού ≈ {4:.0f} cm² συνολικά', tag, n * args.layer_um / 1000, n, args.layer_um, sum(cover) * px_cm2))
            print(tr("    κάλυψη ανά πέρασμα: ") + ", ".join((f"{c / total_px * 100:.1f}%" if c < total_px / 100 else f"{c / total_px * 100:.0f}%") for c in cover))
            if white_ink:
                white = None                # το 1ο λευκό πέρασμα είναι ήδη το underbase
        if args.emboss_seal:
            if white_ink:
                # το βερνίκι του χρώματος ΕΙΝΑΙ το σφράγισμα (όχι διπλό). Πού μπαίνει: --varnish-page
                use_varnish = True
            else:
                extra_pages.append((f"{args.varnish_name} seal", vmask.copy(), args.varnish_name))
        save_rgba(relief_preview(final[..., :3], mask, q, args.dpi),
                  aux(f"preview_relief.png"), args.dpi)
        print(tr("  ανάγλυφο: {0} επίπεδα, πηγή '{1}', τρόπος '{2}'", n, args.emboss_from, args.emboss)
              + (tr(", + σφράγισμα βερνικιού") if args.emboss_seal else ""))

    if args.white_passes > 1 and not args.no_white and white_full is not None:
        extra_w = [(f"{args.white_name} opacity {k}", white_full.copy(), args.white_name)
                   for k in range(1, args.white_passes)]
        pre_pages = extra_w + pre_pages            # πρώτα το επιπλέον λευκό, μετά (αν υπάρχει) το ανάγλυφο
        print(tr('  λευκό: {0} περάσματα (+{1} σελίδες πριν το χρώμα)', args.white_passes, len(extra_w)))

    layout = args.layout
    if layout == "single" and args.double_sided:
        print(tr("  ℹ διπλή όψη: πίσω και μπροστά χρώμα δεν χωράνε σε μία σελίδα → βγαίνει σε σελίδες"))
        layout = "pages"
    white_gray = None
    if layout == "single":
        # ΟΛΑ σε μία σελίδα (όπως το PDF από CorelDRAW που τυπώθηκε σωστά στον Grando):
        # Color + λευκό + βερνίκι ως layers. Επιπλέον περάσματα/ύψος = ρύθμιση στο Flexi.
        pre_pages, extra_pages = [], []
        if args.white_passes > 1:
            print(tr('  ℹ μία σελίδα: τα {0} περάσματα λευκού τα ρυθμίζεις στο Flexi (ή διάλεξε «πολλές σελίδες»)', args.white_passes))
        if args.emboss in ("passes", "both"):
            # ύψος ως απόχρωση του spot: k περάσματα από τα N → k/N (το 1/N = ένα πέρασμα = βάση)
            relief_mask = (shape if shape is not None else make_choked(mask, choke_px)) if white_ink else mask
            lv = np.where(relief_mask, np.maximum(q, 1.0 / n), 0).astype(np.float32)
            if white_ink:
                white_gray, white = lv, None
                use_varnish = args.uv or args.varnish or args.emboss_seal
            else:
                varnish_gray, use_varnish = lv, False
            ink_name = args.white_name if white_ink else args.varnish_name
            print(tr('  μία σελίδα: ανάγλυφο ως απόχρωση του {0}: 100% = {1} περάσματα, {2:.0f}% = 1 πέρασμα → στο Flexi βάλε το {3} να τυπώνει {4} φορές', ink_name, n, 100 / n, ink_name, n))

    varnish_page = args.varnish_page or ("separate" if (args.emboss or args.double_sided) else "same")
    if layout == "single":
        varnish_page = "same"
    if use_varnish and varnish_gray is None and varnish_page == "separate":
        # χρώμα και βερνίκι στην ίδια κεφαλή: πρώτα τυπώνεται/στεγνώνει το χρώμα, μετά σελίδα βερνικιού
        extra_pages.append((args.varnish_name, vmask.copy(), args.varnish_name,
                            float(np.clip(args.varnish_tint / 100.0, 0, 1))))
        use_varnish = False

    result["outdir"] = outdir
    result["print_png"] = out_png
    if not args.no_pdf:
        main_kw = dict(rgb=final[..., :3], mask=mask_c, dpi=args.dpi,
                       white_tint=float(np.clip(args.white_tint / 100.0, 0.05, 1)),
                       cut_paths=cut_paths, cut_name=args.cut_name,
                       white_mask=None if (args.no_white or white is None) else white,
                       white_gray=None if args.no_white else white_gray,
                       varnish_mask=vmask if use_varnish else None,
                       white_name=args.white_name, varnish_name=args.varnish_name,
                       varnish_tint=np.clip(args.varnish_tint / 100.0, 0, 1),
                       varnish_gray=varnish_gray)
        want_pdf = args.format != "eps"
        if args.format in ("eps", "pdf+eps"):
            hh, ww = mask.shape
            ep = eps_pages(pre_pages, main_kw, extra_pages, args.white_name, args.varnish_name)
            eps_files = []
            for i, (label, lay) in enumerate(ep, 1):
                if len(ep) == 1:
                    ep_path = os.path.join(outdir, f"{base}_flexi.eps")
                else:
                    slug = "".join(c if c.isalnum() else "_" for c in label).strip("_")
                    ep_path = os.path.join(outdir, f"{base}_{i:02d}_{slug}.eps")
                write_eps(ep_path, lay, ww, hh, args.dpi)
                eps_files.append(ep_path)
            result["eps"] = eps_files
            if not want_pdf:
                result["pdf"] = eps_files[len(pre_pages)] if len(eps_files) > 1 else eps_files[0]
            print(tr('  EPS ({0} αρχείο/α, με τη σειρά εκτύπωσης): ', len(eps_files))
                  + ", ".join(os.path.basename(e) for e in eps_files))
        if not want_pdf:
            pass
        elif layout == "files":
            files = write_job_files(os.path.join(outdir, base), pre_pages, main_kw, extra_pages, args.dpi,
                                    args.white_name, args.varnish_name)
            result["pdf"] = files[len(pre_pages)]
            result["files"] = files
            print(tr('  {0} αρχεία PDF με τη σειρά εκτύπωσης:', len(files)))
            for f_ in files:
                print(f"    {os.path.basename(f_)}")
            print(tr("  Flexi 21+: Production Manager → διάλεξε όλα με τη σειρά → δεξί κλικ «Create layer job»"))
        else:
            pdf_path = os.path.join(outdir, f"{base}_flexi.pdf")
            result["pdf"] = pdf_path
            write_flexi_pdf(pdf_path, pre_pages=pre_pages, extra_pages=extra_pages, **main_kw)
        # .ai για Illustrator / RIP: τα σημερινά .ai είναι PDF-compatible (ίδια δομή, spot, overprint, layers)
        if args.format in ("ai", "both"):
            import shutil
            made = []
            for f_ in (result.get("files") or [result["pdf"]]):
                ai_path = f_[:-4] + ".ai"
                (shutil.move if args.format == "ai" else shutil.copyfile)(f_, ai_path)
                made.append(ai_path)
            if args.format == "ai":
                if result.get("files"):
                    result["files"] = made
                    result["pdf"] = made[len(pre_pages)]
                else:
                    result["pdf"] = made[0]
            result["ai"] = made
            print(tr('  Illustrator: {0} (ανοίγει στο Illustrator και σε RIP με AI)', ', '.join(os.path.basename(m) for m in made)))
        parts = ([tr('{0} σελίδες πριν (λευκό/πίσω όψη)', len(pre_pages))] if pre_pages else []) + ["Color"] + \
                ([] if (args.no_white or white is None) else [f"{args.white_name} (overprint)"]) + \
                ([tr('{0} ανάγλυφο (overprint)', args.white_name)] if (white_gray is not None and not args.no_white) else []) + \
                ([f"{args.varnish_name} " + (tr("ανάγλυφο") if varnish_gray is not None else f"{args.varnish_tint:g}%")
                  + " (overprint)"] if (use_varnish or varnish_gray is not None) else [])
        if extra_pages:
            parts.append(tr('+{0} σελίδες βερνικιού μετά', len(extra_pages)))
        if layout != "files" and want_pdf:
            print(f"  PDF Flexi ({tr('1 σελίδα') if not (pre_pages or extra_pages) else tr('{0} σελίδες', len(pre_pages) + 1 + len(extra_pages))}): "
              f"{' + '.join(parts)}")

    h, w = mask.shape
    if shape is not None:
        # στην προεπισκόπηση το περίγραμμα/κενά φαίνονται λευκά, όπως θα τυπωθούν
        final = final.copy()
        sw = shape & ~mask
        final[sw, :3] = 1.0
        final[..., 3] = shape.astype(np.float32)
    save_rgba(draw_cut(preview_on(final, (0, 0, 0)), cut_paths, args.dpi), aux(f"preview_black.png"), args.dpi)
    save_rgba(draw_cut(preview_on(final, (1, 1, 1)), cut_paths, args.dpi), aux(f"preview_white.png"), args.dpi)
    result["preview"] = aux(f"preview_white.png")
    if args.emboss:
        result["preview_relief"] = aux(f"preview_relief.png")
    if args.double_sided:
        result["preview_back"] = aux(f"preview_back.png")
    result["check_thin"] = aux(f"check_thin.png")
    ck = checker(h, w)
    a = final[..., 3:4]
    save_rgba(np.concatenate([final[..., :3] * a + ck * (1 - a), np.ones_like(a)], -1),
              aux(f"preview_transparent.png"), args.dpi)

    if not args.no_pdf:
        spots = ([] if args.no_white else [tr('{0} → Λευκό', args.white_name)]) + \
                ([tr('{0} → γραμμή κοπής', args.cut_name)] if cut_paths else []) + \
                ([tr('{0} → Βερνίκι', args.varnish_name)] if (use_varnish or varnish_gray is not None or any(
                    (not isinstance(p_, dict)) and len(p_) > 2 and p_[2] == args.varnish_name
                    for p_ in pre_pages + extra_pages)) else [])
        print(tr("  ☐ Flexi «RIP & Print»: ΞΕΤΣΕΚΑΡΕ «Ignore overprint» · τσέκαρε «Use Printer Spot Colors» (")
              + ", ".join(spots) + tr(") · color mode με λευκό/βερνίκι (π.χ. CMYKWV)"))
    if args.keep != "all":
        print(tr('  (κρατήθηκε μόνο {0}· μάσκες/περάσματα PNG: --keep all)', tr('το PDF') if args.keep == 'pdf' else tr('το PDF + προεπισκοπήσεις')))
    print(tr('✔ έτοιμο → {0}', outdir))
    return result


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        run(args)
    except UserError as ex:
        sys.exit(f"✖ {ex}")


if __name__ == "__main__":
    main()
