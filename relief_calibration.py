#!/usr/bin/env python3
"""
relief_calibration.py - PDF δοκιμής για να μετρήσεις πόσο ύψος βγάζει ΕΝΑ πέρασμα
λευκού ή βερνικιού στον εκτυπωτή σου (π.χ. Grando UV 6090 μέσω Flexi).

Τι τυπώνει:
  * Σκάλα με N τετράγωνα: το τετράγωνο «k» παίρνει k περάσματα (1, 2, 3 ... N)
  * Μια σειρά γραμμών με πάχος 0.2 - 1.5 mm με όλα τα περάσματα: δείχνει πόσο λεπτή
    λεπτομέρεια «κρατάει» ψηλά χωρίς να απλώσει
  * Αριθμούς με χρώμα δίπλα σε κάθε δοκιμή

Μετά την εκτύπωση:
  1. Μέτρα με παχύμετρο/μικρόμετρο το ψηλότερο τετράγωνο (N) και το υπόστρωμα δίπλα του.
  2. µm ανά πέρασμα = (ύψος τετραγώνου N - ύψος υποστρώματος) / N
  3. Βάλε αυτό το νούμερο στο --layer-um του dtf_halftone.py.
  Αν τα πρώτα τετράγωνα δεν διαφέρουν μεταξύ τους, κοίτα από πού και πέρα το ύψος ανεβαίνει γραμμικά.

Χρήση:
  python relief_calibration.py                    # βερνίκι, 10 βήματα
  python relief_calibration.py --ink white --steps 12
"""
import argparse
import os
import sys
import tempfile

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from i18n import tr

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from flexi_pdf import write_flexi_pdf


def mm(v, dpi):
    return int(round(v / 25.4 * dpi))


def get_font(px):
    for name in ("arialbd.ttf", "arial.ttf", "DejaVuSans-Bold.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, px)
        except OSError:
            pass
    try:
        return ImageFont.load_default(size=px)
    except TypeError:
        return ImageFont.load_default()


def preview_path(out):
    """Η προεπισκόπηση πάει στον προσωρινό φάκελο (δεν γεμίζει τον φάκελο του χρήστη)."""
    d = os.path.join(tempfile.gettempdir(), "DTF_Studio")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, os.path.basename(out)[:-4] + "_preview.png")


def build_parser():
    p = argparse.ArgumentParser(description=tr("PDF βαθμονόμησης ύψους ανάγλυφου για Flexi"))
    p.add_argument("--ink", choices=["varnish", "white"], default="varnish",
                   help=tr("varnish = περάσματα βερνικιού μετά το χρώμα, white = περάσματα λευκού πριν το χρώμα"))
    p.add_argument("--steps", type=int, default=10, help=tr("πόσα βήματα (= μέγιστα περάσματα)"))
    p.add_argument("--square-mm", type=float, default=15, help=tr("πλευρά κάθε τετραγώνου σε mm"))
    p.add_argument("--gap-mm", type=float, default=6, help=tr("κενό ανάμεσα στα τετράγωνα"))
    p.add_argument("--per-row", type=int, default=5, help=tr("τετράγωνα ανά σειρά"))
    p.add_argument("--dpi", type=int, default=300)
    p.add_argument("--white-name", default="White")
    p.add_argument("--varnish-name", default="RDG_GLOSS")
    p.add_argument("--layout", choices=["single", "pages"], default="single",
                   help=tr("single = ΜΙΑ σελίδα: το τετράγωνο k έχει απόχρωση k/N στο spot (το Flexi τυπώνει το "
                        "spot N φορές) - ίδια λογική με το ανάγλυφο του dtf_halftone. pages = μία σελίδα ανά πέρασμα"))
    p.add_argument("-o", "--out", default=None, help=tr("αρχείο PDF εξόδου"))
    return p


def run(args):
    """Φτιάχνει το PDF δοκιμής. Επιστρέφει τη διαδρομή του."""
    dpi, n = args.dpi, max(1, args.steps)
    sq, gap = mm(args.square_mm, dpi), mm(args.gap_mm, dpi)
    margin, label_h = mm(8, dpi), mm(6, dpi)
    rows = (n + args.per_row - 1) // args.per_row
    cols = min(n, args.per_row)

    # γραμμές πάχους (mm) για τη δοκιμή λεπτομέρειας
    line_w = [0.2, 0.3, 0.4, 0.5, 0.7, 1.0, 1.5]
    line_len = mm(25, dpi)
    line_gap = mm(8, dpi)
    lines_block_w = sum(mm(w, dpi) for w in line_w) + line_gap * (len(line_w) - 1)

    grid_w = cols * sq + (cols - 1) * gap
    W = 2 * margin + max(grid_w, lines_block_w)
    title_h = mm(10, dpi)
    grid_h = rows * (sq + label_h + gap)
    H = margin + title_h + grid_h + line_len + label_h + mm(4, dpi) + margin

    height = np.zeros((H, W), np.int32)          # πόσα περάσματα σε κάθε pixel
    label_img = Image.new("L", (W, H), 0)         # 255 = κείμενο (χρώμα)
    draw = ImageDraw.Draw(label_img)
    font = get_font(mm(3.5, dpi))
    font_big = get_font(mm(4.5, dpi))

    ink_name = args.white_name if args.ink == "white" else args.varnish_name
    draw.text((margin, margin), f"Relief test - {ink_name} - {n} steps - {args.square_mm:g}mm",
              fill=255, font=font_big)

    y0 = margin + title_h
    for k in range(1, n + 1):
        r, c = divmod(k - 1, args.per_row)
        x = margin + c * (sq + gap)
        y = y0 + r * (sq + label_h + gap)
        height[y:y + sq, x:x + sq] = k
        draw.text((x, y + sq + mm(1, dpi)), f"{k}x", fill=255, font=font)

    # δοκιμή λεπτών γραμμών με όλα τα περάσματα
    ly = y0 + grid_h
    x = margin
    for wmm in line_w:
        lw = max(1, mm(wmm, dpi))
        height[ly:ly + line_len, x:x + lw] = n
        draw.text((x, ly + line_len + mm(1, dpi)), f"{wmm:g}", fill=255, font=font)
        x += lw + line_gap

    labels = np.asarray(label_img) > 127
    passes = [height >= k for k in range(1, n + 1)]

    rgb = np.zeros((H, W, 3), np.float32)        # μαύρο κείμενο
    page_items = [(f"{ink_name} pass {k}", m, ink_name) for k, m in enumerate(passes, 1)]
    out = args.out or os.path.join(os.path.dirname(os.path.abspath(__file__)), "calibration",
                                   f"relief_test_{args.ink}_{n}steps.pdf")
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    if args.layout == "single":
        lv = (height / n).astype(np.float32)          # k περάσματα → k/N
        if args.ink == "white":
            # τα νούμερα παίρνουν λευκό ενός περάσματος (1/N) για να φαίνονται
            write_flexi_pdf(out, rgb, labels, dpi, white_gray=np.maximum(lv, labels / n),
                            white_name=args.white_name, varnish_name=args.varnish_name)
        else:
            write_flexi_pdf(out, rgb, labels, dpi, white_mask=labels, varnish_gray=lv,
                            white_name=args.white_name, varnish_name=args.varnish_name)
    else:
        write_flexi_pdf(out, rgb, labels, dpi,
                        white_mask=labels,                     # λευκό κάτω από τα νούμερα (φαίνονται και σε σκούρο)
                        white_name=args.white_name, varnish_name=args.varnish_name,
                        pre_pages=page_items if args.ink == "white" else (),
                        extra_pages=page_items if args.ink == "varnish" else ())

    # προεπισκόπηση: πιο σκούρο = περισσότερα περάσματα
    prev = 255 - (height * (200 // n)).astype(np.uint8)
    prev[labels] = 0
    Image.fromarray(prev, "L").save(preview_path(out), dpi=(dpi, dpi))

    print(f"✔ {out}")
    if args.layout == "single":
        print(tr('  μέγεθος {0:.0f} x {1:.0f} mm, 1 σελίδα: Color + {2} με απόχρωση k/{3} ({4:.0f}% = 1 πέρασμα)', W / dpi * 25.4, H / dpi * 25.4, ink_name, n, 100 / n))
        print(tr('  Στο Flexi βάλε το {0} να τυπώνει {1} φορές. Μέτρα το τετράγωνο {2}x, αφαίρεσε το υπόστρωμα, διαίρεσε με {3} → «Πάχος περάσματος». Αν τα τετράγωνα δεν ανεβαίνουν σκαλί-σκαλί, το Flexi δεν μετατρέπει την απόχρωση σε ύψος → χρησιμοποίησε «πολλές σελίδες»', ink_name, n, n, n))
    else:
        order = (tr('{0} σελίδες {1} → νούμερα (Color + White)', n, ink_name) if args.ink == "white"
                 else tr('νούμερα (Color + White) → {0} σελίδες {1}', n, ink_name))
        print(tr('  μέγεθος {0:.0f} x {1:.0f} mm, σειρά σελίδων: {2}', W / dpi * 25.4, H / dpi * 25.4, order))
        print(tr('  Τύπωσε ΟΛΕΣ τις σελίδες στην ίδια θέση. Μέτρα το τετράγωνο {0}x, αφαίρεσε το υπόστρωμα, διαίρεσε με {1} → --layer-um', n, n))
    return out


def main(argv=None):
    run(build_parser().parse_args(argv))


if __name__ == "__main__":
    main()
