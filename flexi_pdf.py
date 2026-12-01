"""
flexi_pdf.py - Γράφει PDF για FlexiPRINT / UV εκτυπωτές με:
  * Layer "Color"   : η εικόνα (RGB) με διαφάνεια
  * Layer "White"   : spot χρώμα (Separation) με OVERPRINT, από πάνω από το χρώμα
  * Layer "Varnish" : spot χρώμα (Separation) με OVERPRINT και ρυθμιζόμενη απόχρωση (tint %)

Το λευκό και το βερνίκι είναι overprint, άρα δεν «σβήνουν» το χρώμα από κάτω.
Στο Flexi αντιστοιχίζεις τα ονόματα των spot (π.χ. "White", "Varnish") στα κανάλια του εκτυπωτή.
Δεν χρειάζεται καμία εξωτερική βιβλιοθήκη PDF.
"""
import zlib

import numpy as np


def _name(s):
    # PDF name: μόνο ASCII· κενά/ειδικοί χαρακτήρες γίνονται #xx (UTF-8 bytes για μη-ASCII)
    out = ""
    for ch in s:
        if ch.isascii() and (ch.isalnum() or ch in "-_."):
            out += ch
        else:
            out += "".join("#%02X" % b for b in ch.encode("utf-8"))
    return "/" + out


def _text(s):
    # PDF string για ονόματα layers: μόνο ASCII, χωρίς παρενθέσεις/backslash
    return "".join(ch if 32 <= ord(ch) < 127 and ch not in "()" + chr(92) else "_" for ch in str(s))


class _PDF:
    def __init__(self):
        self.objs = []

    def add(self, body):
        self.objs.append(body)
        return len(self.objs)

    def set(self, num, body):
        self.objs[num - 1] = body

    def stream(self, dict_str, data, compress=True):
        if compress:
            data = zlib.compress(data, 9)
            dict_str = dict_str.rstrip(">") + " /Filter /FlateDecode >>"
        dict_str = dict_str.rstrip(">") + f" /Length {len(data)} >>"
        return dict_str.encode("latin-1") + b"\nstream\n" + data + b"\nendstream"

    def write(self, path, root):
        out = bytearray(b"%PDF-1.6\n%\xe2\xe3\xcf\xd3\n")
        offsets = []
        for i, body in enumerate(self.objs, 1):
            offsets.append(len(out))
            if isinstance(body, str):
                body = body.encode("latin-1")
            out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
        xref = len(out)
        out += f"xref\n0 {len(self.objs) + 1}\n0000000000 65535 f \n".encode()
        for off in offsets:
            out += f"{off:010d} 00000 n \n".encode()
        out += f"trailer\n<< /Size {len(self.objs) + 1} /Root {root} 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
        with open(path, "wb") as f:
            f.write(out)


WHITE_PREVIEW = (0.6, 0.0, 0.0, 0.0)      # πώς φαίνονται τα spot στην οθόνη (μόνο εμφάνιση)
VARNISH_PREVIEW = (0.0, 0.0, 0.6, 0.0)


def _bits(mask):
    """bool HxW -> 1-bit γραμμές (κάθε γραμμή γεμίζει σε byte), 1 = μελάνι."""
    return np.packbits(mask.astype(np.uint8), axis=1).tobytes()


def write_flexi_pdf(path, rgb, mask, dpi, white_mask=None, varnish_mask=None,
                    white_name="White", varnish_name="RDG_GLOSS", varnish_tint=1.0,
                    white_preview_cmyk=(0.6, 0.0, 0.0, 0.0), varnish_preview_cmyk=(0.0, 0.0, 0.6, 0.0),
                    varnish_gray=None, extra_pages=(), pre_pages=(), white_gray=None, white_tint=1.0,
                    cut_paths=None, cut_name="CutContour"):
    """
    rgb          : float HxWx3 0..1 ή None (σελίδα μόνο με λευκό/βερνίκι, χωρίς χρώμα)
    mask         : bool HxW - πού υπάρχει χρώμα (διαφάνεια της εικόνας)
    white_mask   : bool HxW ή None
    varnish_mask : bool HxW ή None
    varnish_tint : 0..1 (π.χ. 0.5 = 50% απόχρωση βερνικιού)
    *_preview_cmyk : πώς εμφανίζεται το spot σε προγράμματα που δεν το ξέρουν (μόνο για οθόνη)
    white_gray   : float HxW 0..1 ή None - λευκό με απόχρωση ανά σημείο (ανάγλυφο από λευκό σε ΜΙΑ σελίδα:
                   1/N = ένα πέρασμα, 100% = N περάσματα). Αν δοθεί, χρησιμοποιείται αντί για white_mask.
    varnish_gray : float HxW 0..1 ή None - βερνίκι με διαφορετική απόχρωση σε κάθε σημείο
                   (ανάγλυφο: 100% = ψηλότερο). Αν δοθεί, χρησιμοποιείται αντί για varnish_mask.
    extra_pages  : λίστα (label, mask[, spot[, tint]]) - σελίδες ΜΕΤΑ την κύρια, μία ανά πέρασμα
                   (spot default = varnish_name, tint default = 1). Για ανάγλυφο/βερνίκι πάνω από το χρώμα.
    pre_pages    : ίδια μορφή, σελίδες ΠΡΙΝ την κύρια (π.χ. ανάγλυφο από λευκό κάτω από το χρώμα).
                   Ένα στοιχείο μπορεί να είναι και dict {"label", "rgb", "mask"} = σελίδα χρώματος
                   (π.χ. η πίσω όψη αυτοκόλλητου διπλής όψης)
    """
    h, w = mask.shape
    W = w / dpi * 72.0
    H = h / dpi * 72.0
    pdf = _PDF()

    catalog = pdf.add("")      # συμπληρώνεται στο τέλος
    pages = pdf.add("")
    page = pdf.add("")

    # --- εικόνα χρώματος + soft mask ---
    def color_image(rgb_, mask_):
        smask = pdf.add(pdf.stream(
            f"<< /Type /XObject /Subtype /Image /Width {w} /Height {h} /ColorSpace /DeviceGray "
            f"/BitsPerComponent 8 >>", (mask_.astype(np.uint8) * 255).tobytes()))
        rgb8 = (np.clip(rgb_, 0, 1) * 255 + 0.5).astype(np.uint8)
        rgb8[~mask_] = 255
        return pdf.add(pdf.stream(
            f"<< /Type /XObject /Subtype /Image /Width {w} /Height {h} /ColorSpace /DeviceRGB "
            f"/BitsPerComponent 8 /SMask {smask} 0 R >>", rgb8.tobytes()))

    im_color = color_image(rgb, mask) if rgb is not None else None   # rgb=None: σελίδα μόνο με spot

    # --- overprint graphics state ---
    gs_op = pdf.add("<< /Type /ExtGState /OP true /op true /OPM 1 >>")

    # --- optional content layers (φαίνονται σαν layers σε Acrobat/Illustrator) ---
    layer_ocgs, xobjects, props, content = [], {}, {}, []
    if im_color is not None:
        ocg_color = pdf.add("<< /Type /OCG /Name (Color) >>")
        layer_ocgs.append(ocg_color)
        xobjects["ImC"] = im_color
        props["ocC"] = ocg_color
        content.append(f"/OC /ocC BDC q {W:.4f} 0 0 {H:.4f} 0 0 cm /ImC Do Q EMC")
    colorspaces = {}

    cs_cache = {}

    def sep_cs(spot, preview):
        if spot not in cs_cache:
            fn = pdf.add(f"<< /FunctionType 2 /Domain [0 1] /C0 [0 0 0 0] "
                         f"/C1 [{' '.join(f'{v:.3f}' for v in preview)}] /N 1 >>")
            cs_cache[spot] = pdf.add(f"[/Separation {_name(spot)} /DeviceCMYK {fn} 0 R]")
        return cs_cache[spot]

    def spot_layer(key, m, spot, tint, preview, label, gray=None,
                   xobjects=xobjects, colorspaces=colorspaces, props=props, content=content):
        cs = sep_cs(spot, preview)
        ocg = pdf.add(f"<< /Type /OCG /Name ({_text(label)}) >>")
        layer_ocgs.append(ocg)
        colorspaces["CS" + key] = cs
        props["oc" + key] = ocg
        if gray is None:
            img = pdf.add(pdf.stream(
                f"<< /Type /XObject /Subtype /Image /Width {w} /Height {h} /ImageMask true "
                f"/BitsPerComponent 1 /Decode [1 0] >>", _bits(m)))
            xobjects["Im" + key] = img
            content.append(f"/OC /oc{key} BDC q /GSop gs /CS{key} cs {tint:.4f} scn "
                           f"{W:.4f} 0 0 {H:.4f} 0 0 cm /Im{key} Do Q EMC")
        else:
            # εικόνα απευθείας στο κανάλι του spot: κάθε pixel έχει τη δική του απόχρωση
            g8 = (np.clip(gray, 0, 1) * 255 + 0.5).astype(np.uint8)
            img = pdf.add(pdf.stream(
                f"<< /Type /XObject /Subtype /Image /Width {w} /Height {h} /ColorSpace {cs} 0 R "
                f"/BitsPerComponent 8 /Mask [0 0] >>", g8.tobytes()))
            # /Mask [0 0]: όπου η απόχρωση είναι 0% δεν ζωγραφίζεται τίποτα. Αλλιώς η εικόνα καλύπτει ΟΛΟ το
            # ορθογώνιο: στην οθόνη κρύβει το χρώμα, και με «Ignore overprint» θα το έσβηνε και στην εκτύπωση.
            xobjects["Im" + key] = img
            content.append(f"/OC /oc{key} BDC q /GSop gs "
                           f"{W:.4f} 0 0 {H:.4f} 0 0 cm /Im{key} Do Q EMC")

    if white_gray is not None:
        spot_layer("W", None, white_name, 1.0, white_preview_cmyk, "White relief", gray=white_gray)
    elif white_mask is not None:
        spot_layer("W", white_mask, white_name, white_tint, white_preview_cmyk, "White")
    if varnish_gray is not None:
        spot_layer("V", None, varnish_name, 1.0, varnish_preview_cmyk, "Varnish relief", gray=varnish_gray)
    elif varnish_mask is not None:
        spot_layer("V", varnish_mask, varnish_name, varnish_tint, varnish_preview_cmyk, "Varnish")

    if cut_paths:
        # γραμμή κοπής: διανυσματική διαδρομή (stroke) σε spot «CutContour», overprint, στο δικό της layer.
        # Το Flexi την αναγνωρίζει ως κοπή (όπως από Illustrator/CorelDRAW).
        cs = sep_cs(cut_name, (0.0, 1.0, 0.0, 0.0))
        ocg = pdf.add(f"<< /Type /OCG /Name ({_text(cut_name)}) >>")
        layer_ocgs.append(ocg)
        colorspaces["CSK"] = cs
        props["ocK"] = ocg
        kk = 72.0 / dpi
        ops = []
        for pts in cut_paths:
            seg = [f"{x * kk:.3f} {H - y * kk:.3f}" for x, y in pts]
            ops.append(seg[0] + " m " + " l ".join(seg[1:]) + " l h")
        content.append("/OC /ocK BDC q /GSop gs /CSK CS 1 SCN 0.25 w 1 j 1 J\n" + "\n".join(ops) + "\nS Q EMC")

    def d(prefix_map):
        return "<< " + " ".join(f"/{k} {v} 0 R" for k, v in prefix_map.items()) + " >>"

    def finish_page(page_obj, xo, csd, pr, cont):
        content_obj = pdf.add(pdf.stream("<< >>", "\n".join(cont).encode("latin-1")))
        res = (f"<< /XObject {d(xo)} /ExtGState << /GSop {gs_op} 0 R >> "
               f"/Properties {d(pr)}" + (f" /ColorSpace {d(csd)}" if csd else "") + " >>")
        pdf.set(page_obj, f"<< /Type /Page /Parent {pages} 0 R /MediaBox [0 0 {W:.4f} {H:.4f}] "
                          f"/TrimBox [0 0 {W:.4f} {H:.4f}] /Resources {res} /Contents {content_obj} 0 R >>")

    finish_page(page, xobjects, colorspaces, props, content)

    def pass_page(i, item):
        if isinstance(item, dict):                 # σελίδα χρώματος: {"label", "rgb", "mask"}
            pg = pdf.add("")
            ocg = pdf.add(f"<< /Type /OCG /Name ({_text(item['label'])}) >>")
            layer_ocgs.append(ocg)
            im = color_image(item["rgb"], item["mask"])
            finish_page(pg, {f"ImP{i}": im}, {}, {f"ocP{i}": ocg},
                        [f"/OC /ocP{i} BDC q {W:.4f} 0 0 {H:.4f} 0 0 cm /ImP{i} Do Q EMC"])
            return pg
        label, m = item[0], item[1]
        spot = item[2] if len(item) > 2 else varnish_name
        tint = item[3] if len(item) > 3 else 1.0
        preview = white_preview_cmyk if spot == white_name else varnish_preview_cmyk
        pg = pdf.add("")
        xo, csd, pr, cont = {}, {}, {}, []
        spot_layer(f"P{i}", m, spot, tint, preview, label,
                   xobjects=xo, colorspaces=csd, props=pr, content=cont)
        finish_page(pg, xo, csd, pr, cont)
        return pg

    kids = [pass_page(f"a{i}", it) for i, it in enumerate(pre_pages, 1)]
    kids.append(page)
    kids += [pass_page(i, it) for i, it in enumerate(extra_pages, 1)]
    pdf.set(pages, f"<< /Type /Pages /Kids [{' '.join(f'{k} 0 R' for k in kids)}] /Count {len(kids)} >>")
    refs = " ".join(f"{o} 0 R" for o in layer_ocgs)
    pdf.set(catalog, f"<< /Type /Catalog /Pages {pages} 0 R "
                     f"/OCProperties << /OCGs [{refs}] /D << /Order [{refs}] /ON [{refs}] >> >> >>")
    pdf.write(path, catalog)


def write_job_files(prefix, pre_pages, main, extra_pages, dpi, white_name, varnish_name):
    """Κάθε πέρασμα σε ΞΕΧΩΡΙΣΤΟ PDF, αριθμημένο με τη σειρά εκτύπωσης, για το «Create layer job» του Flexi.
    main: dict με τα ορίσματα της κύριας σελίδας (rgb, mask, white_mask, ...). Επιστρέφει λίστα αρχείων."""
    files, idx = [], 0

    def slug(t):
        return "".join(c if c.isalnum() else "_" for c in t).strip("_")

    def one(item):
        nonlocal idx
        idx += 1
        if isinstance(item, dict):                         # σελίδα χρώματος (π.χ. πίσω όψη)
            path = f"{prefix}_{idx:02d}_{slug(item['label'])}.pdf"
            write_flexi_pdf(path, item["rgb"], item["mask"], dpi, white_name=white_name, varnish_name=varnish_name)
        else:
            label, m = item[0], item[1]
            spot = item[2] if len(item) > 2 else varnish_name
            tint = item[3] if len(item) > 3 else 1.0
            path = f"{prefix}_{idx:02d}_{slug(label)}.pdf"
            if spot == white_name:
                write_flexi_pdf(path, None, m, dpi, white_mask=m, white_name=white_name, varnish_name=varnish_name)
            else:
                write_flexi_pdf(path, None, m, dpi, varnish_mask=m, varnish_tint=tint,
                                white_name=white_name, varnish_name=spot)
        files.append(path)

    for it in pre_pages:
        one(it)
    idx += 1
    path = f"{prefix}_{idx:02d}_Color.pdf"
    write_flexi_pdf(path, **main)
    files.append(path)
    for it in extra_pages:
        one(it)
    return files


# =====================================================================================
# EPS (PostScript Level 3) για RIP που θέλουν EPS. Μία σελίδα ανά αρχείο.
# Χρώμα = εικόνα RGB (λευκό έξω από το σχέδιο = καθόλου μελάνι), λευκό/βερνίκι = Separation spot με overprint.
# =====================================================================================
import base64 as _b64


def _ps_data(raw):
    """zlib + ASCII85, για «currentfile /ASCII85Decode filter /FlateDecode filter»."""
    a85 = _b64.a85encode(zlib.compress(raw, 9), wrapcol=76).decode("ascii")
    return a85 + "~>\n"


def _ps_str(s):
    return "(" + "".join(ch if 32 <= ord(ch) < 127 and ch not in "()\\" else "_" for ch in str(s)) + ")"


def write_eps(path, layers, w, h, dpi):
    """layers: λίστα με dict:
       {"kind":"color", "rgb": float HxWx3, "mask": bool}
       {"kind":"spot", "name", "preview": (c,m,y,k), "mask": bool, "tint": 0..1}  ή  {..., "gray": float 0..1}"""
    W, H = w / dpi * 72.0, h / dpi * 72.0
    spots = []
    for L in layers:
        if L["kind"] in ("spot", "cut") and L["name"] not in [s[0] for s in spots]:
            spots.append((L["name"], L["preview"]))
    out = ["%!PS-Adobe-3.0 EPSF-3.0",
           "%%Creator: DTF Studio",
           f"%%BoundingBox: 0 0 {int(np.ceil(W))} {int(np.ceil(H))}",
           f"%%HiResBoundingBox: 0 0 {W:.4f} {H:.4f}",
           "%%LanguageLevel: 3"]
    if spots:
        out.append("%%DocumentCustomColors: " + " ".join(_ps_str(n) for n, _ in spots))
        for n, p in spots:
            out.append(f"%%CMYKCustomColor: {p[0]:.3f} {p[1]:.3f} {p[2]:.3f} {p[3]:.3f} {_ps_str(n)}")
    out += ["%%EndComments", "%%BeginProlog", "%%EndProlog", "%%Page: 1 1", "save", "0 setgray"]
    imat = f"[{w} 0 0 -{h} 0 {h}]"
    for L in layers:
        if L["kind"] == "cut":
            kk = 72.0 / dpi
            c, m, y, k = L["preview"]
            out.append(f"gsave [/Separation {_ps_str(L['name'])} cvn /DeviceCMYK "
                       f"{{dup {c:.3f} mul exch dup {m:.3f} mul exch dup {y:.3f} mul exch {k:.3f} mul}}] setcolorspace")
            out.append("true setoverprint 1 setcolor 0.25 setlinewidth 1 setlinejoin 1 setlinecap")
            for pts in L["paths"]:
                seg = [f"{px * kk:.3f} {H - py * kk:.3f}" for px, py in pts]
                out.append("newpath " + seg[0] + " moveto " + " lineto ".join(seg[1:]) + " lineto closepath stroke")
            out.append("grestore")
            continue
        out.append(f"gsave {W:.4f} {H:.4f} scale")
        if L["kind"] == "color":
            rgb8 = (np.clip(L["rgb"], 0, 1) * 255 + 0.5).astype(np.uint8)
            rgb8[~L["mask"]] = 255                       # λευκό RGB = καθόλου μελάνι CMYK
            out.append("false setoverprint /DeviceRGB setcolorspace")
            out.append(f"<< /ImageType 1 /Width {w} /Height {h} /BitsPerComponent 8 /Decode [0 1 0 1 0 1] "
                       f"/ImageMatrix {imat} /DataSource currentfile /ASCII85Decode filter /FlateDecode filter >> image")
            out.append(_ps_data(rgb8.tobytes()).rstrip("\n"))
        else:
            c, m, y, k = L["preview"]
            out.append(f"[/Separation {_ps_str(L['name'])} cvn /DeviceCMYK "
                       f"{{dup {c:.3f} mul exch dup {m:.3f} mul exch dup {y:.3f} mul exch {k:.3f} mul}}] setcolorspace")
            out.append("true setoverprint")
            if L.get("gray") is not None:
                g8 = (np.clip(L["gray"], 0, 1) * 255 + 0.5).astype(np.uint8)
                # ImageType 4 + MaskColor [0]: τα 0% δεν ζωγραφίζονται (όπως το /Mask [0 0] στο PDF)
                out.append(f"<< /ImageType 4 /Width {w} /Height {h} /BitsPerComponent 8 /Decode [0 1] /MaskColor [0] "
                           f"/ImageMatrix {imat} /DataSource currentfile /ASCII85Decode filter /FlateDecode filter >> image")
                out.append(_ps_data(g8.tobytes()).rstrip("\n"))
            else:
                out.append(f"{float(L.get('tint', 1.0)):.4f} setcolor")  # (λευκό: --white-tint)
                out.append(f"<< /ImageType 1 /Width {w} /Height {h} /BitsPerComponent 1 /Decode [1 0] "
                           f"/ImageMatrix {imat} /DataSource currentfile /ASCII85Decode filter /FlateDecode filter >> imagemask")
                out.append(_ps_data(_bits(L["mask"])).rstrip("\n"))
        out.append("grestore")
    out += ["restore", "showpage", "%%Trailer", "%%EOF", ""]
    with open(path, "w", encoding="ascii", newline="\n") as f:
        f.write("\n".join(out))


def eps_pages(pre_pages, main, extra_pages, white_name, varnish_name):
    """Μετατρέπει τις σελίδες (όπως του PDF) σε λίστες layers για write_eps, με τη σειρά εκτύπωσης."""
    def from_item(item):
        if isinstance(item, dict):
            return item["label"], [{"kind": "color", "rgb": item["rgb"], "mask": item["mask"]}]
        label, m = item[0], item[1]
        spot = item[2] if len(item) > 2 else varnish_name
        tint = item[3] if len(item) > 3 else 1.0
        prev = WHITE_PREVIEW if spot == white_name else VARNISH_PREVIEW
        return label, [{"kind": "spot", "name": spot, "preview": prev, "mask": m, "tint": tint}]

    pages = [from_item(it) for it in pre_pages]
    lay = []
    if main.get("rgb") is not None:
        lay.append({"kind": "color", "rgb": main["rgb"], "mask": main["mask"]})
    wn, vn = main.get("white_name", white_name), main.get("varnish_name", varnish_name)
    if main.get("white_gray") is not None:
        lay.append({"kind": "spot", "name": wn, "preview": WHITE_PREVIEW, "gray": main["white_gray"]})
    elif main.get("white_mask") is not None:
        lay.append({"kind": "spot", "name": wn, "preview": WHITE_PREVIEW, "mask": main["white_mask"],
                    "tint": float(main.get("white_tint", 1.0))})
    if main.get("varnish_gray") is not None:
        lay.append({"kind": "spot", "name": vn, "preview": VARNISH_PREVIEW, "gray": main["varnish_gray"]})
    elif main.get("varnish_mask") is not None:
        lay.append({"kind": "spot", "name": vn, "preview": VARNISH_PREVIEW, "mask": main["varnish_mask"],
                    "tint": float(main.get("varnish_tint", 1.0))})
    if main.get("cut_paths"):
        lay.append({"kind": "cut", "name": main.get("cut_name", "CutContour"), "preview": (0.0, 1.0, 0.0, 0.0),
                    "paths": main["cut_paths"]})
    pages.append(("Color", lay))
    pages += [from_item(it) for it in extra_pages]
    return pages


# =====================================================================================
# Φύλλο DTF (gang sheet): κάθε σχέδιο μπαίνει ΜΙΑ φορά (χρώμα + λευκό) και επαναλαμβάνεται με «cm».
# =====================================================================================
def write_gang_pdf(path, pieces, sheets, roll_px, dpi, white_name="White", no_white=False, white_tint=1.0):
    """pieces: [{"rgb": uint8 HxWx3, "mask": bool, "white": bool|None}]
       sheets: [(height_px, [(pid, x_px, y_px, rot)])]  - x,y = πάνω-αριστερά, rot=1: 90° αριστερόστροφα.
       Μία σελίδα ανά φύλλο, πλάτος = ρολό. Layers «Color» και «White» (spot, overprint), όπως τα υπόλοιπα PDF."""
    k = 72.0 / dpi
    pdf = _PDF()
    catalog, pages = pdf.add(""), pdf.add("")
    gs_op = pdf.add("<< /Type /ExtGState /OP true /op true /OPM 1 >>")
    ocg_c = pdf.add("<< /Type /OCG /Name (Color) >>")
    ocg_w = pdf.add("<< /Type /OCG /Name (White) >>")
    fn = pdf.add("<< /FunctionType 2 /Domain [0 1] /C0 [0 0 0 0] /C1 [0.600 0.000 0.000 0.000] /N 1 >>")
    cs_w = pdf.add(f"[/Separation {_name(white_name)} /DeviceCMYK {fn} 0 R]")
    img = []
    for p in pieces:
        h, w = p["mask"].shape
        sm = pdf.add(pdf.stream(f"<< /Type /XObject /Subtype /Image /Width {w} /Height {h} /ColorSpace /DeviceGray "
                                f"/BitsPerComponent 8 >>", (p["mask"].astype(np.uint8) * 255).tobytes()))
        ic = pdf.add(pdf.stream(f"<< /Type /XObject /Subtype /Image /Width {w} /Height {h} /ColorSpace /DeviceRGB "
                                f"/BitsPerComponent 8 /SMask {sm} 0 R >>", np.ascontiguousarray(p["rgb"]).tobytes()))
        iw = None
        if p.get("white") is not None and not no_white:
            iw = pdf.add(pdf.stream(f"<< /Type /XObject /Subtype /Image /Width {w} /Height {h} /ImageMask true "
                                    f"/BitsPerComponent 1 /Decode [1 0] >>", _bits(p["white"])))
        img.append((ic, iw, w, h))
    kids = []
    W = roll_px * k
    for h_px, placed in sheets:
        H = h_px * k
        used = sorted({pid for pid, *_ in placed})
        xo = {f"C{pid}": img[pid][0] for pid in used}
        xo.update({f"W{pid}": img[pid][1] for pid in used if img[pid][1]})
        col, wht = [], []
        for pid, x, y, rot in placed:
            _, iw, w, h = img[pid]
            wp, hp, xp, top = w * k, h * k, x * k, H - y * k
            if rot:      # 90° αριστερόστροφα: το κομμάτι πιάνει πλάτος hp και ύψος wp
                m = f"0 {wp:.4f} {-hp:.4f} 0 {xp + hp:.4f} {top - wp:.4f}"
            else:
                m = f"{wp:.4f} 0 0 {hp:.4f} {xp:.4f} {top - hp:.4f}"
            col.append(f"q {m} cm /C{pid} Do Q")
            if iw:
                wht.append(f"q {m} cm /W{pid} Do Q")
        content = "/OC /ocC BDC\n" + "\n".join(col) + "\nEMC"
        if wht:
            content += f"\n/OC /ocW BDC q /GSop gs /CSW cs {white_tint:.4f} scn\n" + "\n".join(wht) + "\nQ EMC"
        cobj = pdf.add(pdf.stream("<< >>", content.encode("latin-1")))
        xo_s = "<< " + " ".join(f"/{n} {o} 0 R" for n, o in xo.items()) + " >>"
        res = (f"<< /XObject {xo_s} /ExtGState << /GSop {gs_op} 0 R >> /ColorSpace << /CSW {cs_w} 0 R >> "
               f"/Properties << /ocC {ocg_c} 0 R /ocW {ocg_w} 0 R >> >>")
        kids.append(pdf.add(f"<< /Type /Page /Parent {pages} 0 R /MediaBox [0 0 {W:.4f} {H:.4f}] "
                            f"/TrimBox [0 0 {W:.4f} {H:.4f}] /Resources {res} /Contents {cobj} 0 R >>"))
    pdf.set(pages, f"<< /Type /Pages /Kids [{' '.join(f'{p} 0 R' for p in kids)}] /Count {len(kids)} >>")
    pdf.set(catalog, f"<< /Type /Catalog /Pages {pages} 0 R /OCProperties << /OCGs [{ocg_c} 0 R {ocg_w} 0 R] "
                     f"/D << /Order [{ocg_c} 0 R {ocg_w} 0 R] /ON [{ocg_c} 0 R {ocg_w} 0 R] >> >> >>")
    pdf.write(path, catalog)
