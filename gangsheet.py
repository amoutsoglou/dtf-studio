#!/usr/bin/env python3
"""
gangsheet.py - Φύλλο DTF (gang sheet): πολλά σχέδια/κομμάτια σε ένα ρολό film (π.χ. 60 cm), τοποθετημένα
με βάση το ΠΡΑΓΜΑΤΙΚΟ τους σχήμα (όχι ορθογώνια), με περιστροφή 90° όπου βολεύει → λιγότερο film.

Κάθε σχέδιο περνάει από την ίδια επεξεργασία με το «DTF ρούχα» (φόντο, halftone, λευκό με choke) ΜΙΑ φορά,
και στο PDF μπαίνει μία φορά και επαναλαμβάνεται όσες φορές χρειάζεται (ελαφρύ αρχείο ακόμα και για μέτρα film).

Χρήση (γραμμή εντολών):
  python gangsheet.py logo.png:28:2 small.png:9:10 --roll-cm 60 --gap-mm 5
     (αρχείο:πλάτος_cm:κομμάτια)
"""
import argparse
import copy
import datetime
import os
import sys

import numpy as np
from PIL import Image
from scipy.signal import fftconvolve
from i18n import tr

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dtf_halftone as E
from flexi_pdf import write_gang_pdf


def _piece(path, width_cm, args):
    """Επεξεργασία ενός σχεδίου όπως στο «DTF ρούχα». Επιστρέφει rgb (uint8), mask, white, κομμένα στο περιεχόμενο."""
    a = copy.copy(args)
    a.input, a.width_cm, a.height_cm = path, width_cm, None
    if a.lpi is None:
        a.lpi = 55 if a.uv else 35
    if a.min_dot_mm is None:
        a.min_dot_mm = 0.2 if a.uv else 0.25
    print(f"► {os.path.basename(path)}  ({width_cm:g} cm)")
    rgba, mask, _ = E.prepare_layer(path, a)
    choke_px = E.mm_to_px(a.choke_mm, a.dpi)
    if a.mode == "am":
        cell_px = a.dpi / a.lpi
    elif a.mode == "fm":
        cell_px = max(3.0, E.mm_to_px(a.min_dot_mm, a.dpi) * 2)
    else:
        cell_px = 3.0
    white = None if a.no_white else E.make_white(mask, choke_px, a.white_dots, cell_px, not a.no_protect_thin)
    rgb_f = rgba[..., :3]
    if getattr(a, "spread_mm", 0) > 0:          # το χρώμα λίγο έξω από τις άκρες, το λευκό μένει
        rgb_f, mask = E.spread_color(rgb_f, mask, rgba[..., 3], a.solid_above, E.mm_to_px(a.spread_mm, a.dpi))
    occ = mask | (white if white is not None else False)
    ys, xs = np.where(occ)
    if not len(ys):
        raise E.UserError(tr('Το σχέδιο {0} βγήκε άδειο (μήπως αφαιρέθηκε όλο ως φόντο;)', os.path.basename(path)))
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    rgb = (np.clip(rgb_f[y0:y1, x0:x1], 0, 1) * 255 + 0.5).astype(np.uint8)
    m = mask[y0:y1, x0:x1]
    rgb[~m] = 255
    return {"name": os.path.basename(path), "rgb": rgb, "mask": m,
            "white": None if white is None else white[y0:y1, x0:x1], "dpi": a.dpi}


def _footprint(occ, gap_px, cell_px):
    """Αποτύπωμα στο πλέγμα: σχήμα + μισό κενό γύρω-γύρω, σε κελιά cell_px (αν ακουμπάει έστω ένα pixel → γεμάτο)."""
    r = max(0, int(round(gap_px / 2)))
    if r:
        import cv2
        k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
        occ = cv2.dilate(np.pad(occ, r).astype(np.uint8), k) > 0
    h, w = occ.shape
    gh, gw = -(-h // cell_px), -(-w // cell_px)
    pad = np.zeros((gh * cell_px, gw * cell_px), bool)
    pad[:h, :w] = occ
    return pad.reshape(gh, cell_px, gw, cell_px).any(axis=(1, 3)), r


def nest(pieces, copies, cols, max_rows, cell_px, gap_px, rotate=True):
    """Τοποθέτηση «πάνω-αριστερά πρώτα» με βάση το σχήμα. Επιστρέφει λίστα φύλλων: [(rows_used, [(pid, gx, gy, rot)])]."""
    fps = []
    for p in pieces:
        occ = p["mask"] | (p["white"] if p["white"] is not None else False)
        fp, r = _footprint(occ, gap_px, cell_px)
        fps.append((fp, r))
    order = sorted([(pid, k) for pid, n in enumerate(copies) for k in range(n)],
                   key=lambda t: -fps[t[0]][0].sum())
    sheets, grid, used, placed = [], np.zeros((max_rows, cols), np.float32), 0, []
    for pid, _ in order:
        fp0 = fps[pid][0]
        opts = [(0, fp0)] + ([(1, np.rot90(fp0, 1))] if rotate and fp0.shape[0] != fp0.shape[1] else [])
        while True:
            best = None
            for rot, fp in opts:
                fh, fw = fp.shape
                if fw > cols or fh > max_rows:
                    continue
                lim = min(max_rows, used + fh)          # μόνο ως εκεί που έχει ήδη γεμίσει + ύψος κομματιού
                region = grid[:lim]
                if region.shape[0] < fh:
                    continue
                hit = fftconvolve(region, fp[::-1, ::-1].astype(np.float32), mode="valid") > 0.5
                free = np.argwhere(~hit)
                if not len(free):
                    continue
                score = free[:, 0] + fh                 # όσο πιο ψηλά τελειώνει το κομμάτι, τόσο καλύτερα
                i = np.lexsort((free[:, 1], score))[0]
                cand = (int(score[i]), int(free[i, 1]), int(free[i, 0]), rot, fp)
                if best is None or cand[:2] < best[:2]:
                    best = cand
            if best is not None:
                _, gx, gy, rot, fp = best[0], best[1], best[2], best[3], best[4]
                grid[gy:gy + fp.shape[0], gx:gx + fp.shape[1]] += fp
                used = max(used, gy + fp.shape[0])
                placed.append((pid, gx, gy, rot))
                break
            if not placed:
                raise E.UserError(tr('Το «{0}» δεν χωράει στο ρολό (πολύ φαρδύ ή πολύ ψηλό)', pieces[pid]['name']))
            sheets.append((used, placed))                # γέμισε το φύλλο → νέο
            grid, used, placed = np.zeros((max_rows, cols), np.float32), 0, []
    if placed:
        sheets.append((used, placed))
    return sheets, [f[1] for f in fps]


def build(items, args, roll_cm=60.0, gap_mm=5.0, margin_mm=5.0, max_len_cm=None, rotate=True,
          out_path=None, fmt="pdf"):
    """items: [(path, width_cm, copies)]. Γράφει το φύλλο (PDF/AI) και μια εικόνα προεπισκόπησης."""
    if not items:
        raise E.UserError(tr("Δεν δόθηκαν σχέδια"))
    dpi = args.dpi
    for p, w, _ in items:
        for lvl, msg in E.preflight(p, w, None, args.dpi, args.remove_bg, (roll_cm - 2 * margin_mm / 10, None)):
            print(tr('  {0} προέλεγχος {1}: {2}', '⚠' if lvl == 'warn' else 'ℹ', os.path.basename(p), msg))
    pieces = [_piece(p, w, args) for p, w, _ in items]
    dpi = pieces[0]["dpi"]                                 # (αν μειώθηκε για μνήμη)
    copies = [max(1, int(n)) for _, _, n in items]
    cell_px = max(4, int(round(E.mm_to_px(2.0, dpi))))   # πλέγμα τοποθέτησης ~2 mm
    gap_px = E.mm_to_px(gap_mm, dpi)
    margin_px = int(round(E.mm_to_px(margin_mm, dpi)))
    roll_px = int(round(roll_cm / 2.54 * dpi))
    cols = (roll_px - 2 * margin_px) // cell_px
    max_rows = int((max_len_cm / 2.54 * dpi) // cell_px) if max_len_cm else int(sum(
        (max(p["mask"].shape) + 2 * gap_px) * n for p, n in zip(pieces, copies)) // cell_px + 10)
    print(tr('  τοποθέτηση: ρολό {0:g} cm, κενό {1:g} mm, περιθώριο {2:g} mm, {3} κομμάτια από {4} σχέδια', roll_cm, gap_mm, margin_mm, sum(copies), len(pieces)))
    sheets, pads = nest(pieces, copies, cols, max_rows, cell_px, gap_px, rotate)

    # από πλέγμα σε pixels του φύλλου (πάνω αριστερά της εικόνας κάθε κομματιού)
    out_sheets = []
    for used, placed in sheets:
        h_px = used * cell_px + 2 * margin_px
        pl = [(pid, margin_px + gx * cell_px + pads[pid], margin_px + gy * cell_px + pads[pid], rot)
              for pid, gx, gy, rot in placed]
        out_sheets.append((h_px, pl))
    if out_path is None:
        d = os.path.dirname(os.path.abspath(items[0][0]))
        out_path = os.path.join(d, "gang_sheet_" + datetime.datetime.now().strftime("%Y%m%d_%H%M") + ".pdf")
    write_gang_pdf(out_path, pieces, out_sheets, roll_px, dpi, args.white_name, no_white=args.no_white,
                   white_tint=float(np.clip(getattr(args, "white_tint", 100) / 100.0, 0.05, 1)))
    if getattr(args, "white_tint", 100) < 100 and not args.no_white:
        print(tr('  λευκό underbase: {0:g}% (ανοιχτό/λευκό ύφασμα)', args.white_tint))
    if getattr(args, "spread_mm", 0) > 0:
        print(tr('  spread χρώματος: {0:g} mm', args.spread_mm))
    total_cm = sum(h for h, _ in out_sheets) / dpi * 2.54
    ink_area = sum(int(pieces[pid]["mask"].sum()) for _, pl in out_sheets for pid, *_ in pl) / dpi ** 2 * 6.4516
    film_area = roll_cm * total_cm
    print(tr('  φύλλα: {0} · μήκος film ≈ {1:.1f} cm (ρολό {2:g} cm) · κάλυψη σχεδίων ≈ {3:.0f}% του film', len(out_sheets), total_cm, roll_cm, ink_area / film_area * 100))
    result = {"pdf": out_path, "outdir": os.path.dirname(out_path), "length_cm": total_cm}
    if fmt in ("ai", "both"):
        import shutil
        ai = out_path[:-4] + ".ai"
        (shutil.move if fmt == "ai" else shutil.copyfile)(out_path, ai)
        if fmt == "ai":
            result["pdf"] = ai
        print(f"  Illustrator: {os.path.basename(ai)}")

    # προεπισκόπηση (σε μικρή κλίμακα): γκρι film, κομμάτια με χρώμα, γραμμή ανάμεσα στα φύλλα
    s = max(1, int(np.ceil(max(roll_px, max(h for h, _ in out_sheets)) / 1600)))
    tiles = []
    for h_px, pl in out_sheets:
        canvas = Image.new("RGB", (roll_px // s, max(1, h_px // s)), (200, 204, 210))
        for pid, x, y, rot in pl:
            p = pieces[pid]
            im = Image.fromarray(p["rgb"])
            al = Image.fromarray((p["mask"] * 255).astype(np.uint8))
            if rot:
                im, al = im.rotate(90, expand=True), al.rotate(90, expand=True)
            sz = (max(1, im.width // s), max(1, im.height // s))
            canvas.paste(im.resize(sz), (x // s, y // s), al.resize(sz))
        tiles.append(canvas)
    prev = Image.new("RGB", (tiles[0].width, sum(t.height for t in tiles) + 8 * (len(tiles) - 1)), (90, 90, 90))
    yy = 0
    for t in tiles:
        prev.paste(t, (0, yy))
        yy += t.height + 8
    import tempfile
    pdir = os.path.join(tempfile.gettempdir(), "DTF_Studio")
    os.makedirs(pdir, exist_ok=True)
    result["sheet_preview"] = os.path.join(pdir, "gang_sheet_preview.png")
    prev.save(result["sheet_preview"])
    print(tr('✔ έτοιμο → {0}', result['pdf']))
    return result


def main(argv=None):
    p = argparse.ArgumentParser(description=tr("Φύλλο DTF (gang sheet) για ρολό film"))
    p.add_argument("items", nargs="+", help=tr("αρχείο:πλάτος_cm:κομμάτια (π.χ. logo.png:28:2)"))
    p.add_argument("--roll-cm", type=float, default=60)
    p.add_argument("--gap-mm", type=float, default=5)
    p.add_argument("--margin-mm", type=float, default=5)
    p.add_argument("--max-len-cm", type=float, default=None, help=tr("μέγιστο μήκος φύλλου (μετά νέο φύλλο)"))
    p.add_argument("--no-rotate", action="store_true")
    p.add_argument("-o", "--out", default=None)
    p.add_argument("--format", choices=["pdf", "ai", "both"], default="pdf")
    ns, rest = p.parse_known_args(argv)
    items = []
    for it in ns.items:
        parts = it.rsplit(":", 2)
        if len(parts) != 3:
            sys.exit(tr('✖ «{0}»: γράψε αρχείο:πλάτος_cm:κομμάτια', it))
        items.append((parts[0], float(parts[1].replace(",", ".")), int(parts[2])))
    args = E.build_parser().parse_args([items[0][0], "--remove-bg", "auto"] + rest)
    try:
        build(items, args, ns.roll_cm, ns.gap_mm, ns.margin_mm, ns.max_len_cm, not ns.no_rotate, ns.out, ns.format)
    except E.UserError as ex:
        sys.exit(f"✖ {ex}")


if __name__ == "__main__":
    main()
