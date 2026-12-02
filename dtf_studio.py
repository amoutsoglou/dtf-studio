#!/usr/bin/env python3
"""
DTF Studio - εφαρμογή με παράθυρο για το dtf_halftone (UV DTF, ανάγλυφο, διπλή όψη, DTF ρούχα).
Τρέχει με:  python dtf_studio.py   (ή σαν DTF_Studio.exe μετά το build_exe.bat)
Μπορείς να σύρεις εικόνες πάνω στο .exe: ανοίγει με αυτές ήδη στη λίστα.
"""
import contextlib
import json
import os
import queue
import sys
import threading
import traceback
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from i18n import tr, LANG, LANGUAGES

APP_NAME = "DTF Studio"
APP_VERSION = "1.0"

if getattr(sys, "frozen", False):                      # μέσα στο .exe (PyInstaller)
    BASE_DIR = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)

SETTINGS_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "DTF_Studio")
SETTINGS_FILE = os.path.join(SETTINGS_DIR, "settings.json")
IMG_TYPES = [(tr("Εικόνες"), "*.png *.jpg *.jpeg *.tif *.tiff *.webp *.bmp"), (tr("Όλα"), "*.*")]

# ----------------------------------------------------------------------------
# Έτοιμες λειτουργίες (presets). Ό,τι δεν αναφέρεται κρατάει την τρέχουσα τιμή.
# ----------------------------------------------------------------------------
COMMON_OFF = dict(emboss="", double_sided=False, back_image="", depth_map="", knockout="", shape="round",
                  mode="am", lpi="", white_passes="1", no_white=False, emboss_invert=False, layout="single")
MODES = [
    ("dtf", tr("DTF ρούχα (halftone)"),
     tr("Εκτυπωτής DTF ρούχων: κουκκίδες στα fades, λευκό με choke. Χωρίς ανάγλυφο, βερνίκι και διπλή όψη "
     "(ο DTF ρούχων δεν τα έχει)."),
     dict(COMMON_OFF, uv=False, remove_bg="auto", width_cm="28", border_mm="0", varnish=False, lpi="35",
          varnish_page="auto", emboss_seal=False)),
    ("gang", tr("Φύλλο DTF σε ρολό (gang sheet)"),
     tr("Πολλά σχέδια/κομμάτια σε ένα ρολό (π.χ. 60 cm) με βάση το σχήμα τους → λιγότερο film. "
     "Πλάτος και τεμάχια ανά σχέδιο: διπλό κλικ στη λίστα."),
     dict(COMMON_OFF, uv=False, remove_bg="auto", width_cm="28", border_mm="0", varnish=False, lpi="35",
          varnish_page="auto", emboss_seal=False)),
    ("sticker", tr("Αυτοκόλλητο UV DTF"),
     tr("Λευκό → χρώμα → βερνίκι, λευκό περίγραμμα, χωρίς φόντο."),
     dict(COMMON_OFF, uv=True, remove_bg="auto", width_cm="8", border_mm="3", varnish=True,
          varnish_page="auto")),
    ("sticker_relief", tr("Αυτοκόλλητο με ανάγλυφο"),
     tr("Λευκά περάσματα για ύψος → χρώμα → βερνίκι. Κάνε πρώτα δοκιμή: το film δεν αγαπάει πολύ ύψος."),
     dict(COMMON_OFF, uv=True, remove_bg="auto", width_cm="8", border_mm="3", varnish=True,
          emboss="passes", emboss_levels="6", emboss_ink="white", emboss_from="bright", emboss_seal=True,
          varnish_page="auto")),
    ("photo_relief", tr("Φωτογραφία με ανάγλυφο (τραπέζι)"),
     tr("Απευθείας στο τραπέζι (ξύλο, plexi, πλακάκι). Ύψος από τις λεπτομέρειες της φωτογραφίας."),
     dict(COMMON_OFF, uv=False, remove_bg="", width_cm="20", border_mm="0", varnish=False,
          emboss="passes", emboss_levels="8", emboss_ink="white", emboss_from="detail", emboss_seal=True,
          varnish_page="auto")),
    ("double", tr("Διπλής όψης (διάφανα)"),
     tr("Χρώμα πίσω (καθρέφτης) → λευκό → χρώμα μπροστά → βερνίκι. Για γυαλί, ακρυλικό, βιτρίνες."),
     dict(COMMON_OFF, uv=True, remove_bg="auto", width_cm="8", border_mm="3", varnish=True,
          double_sided=True, white_passes="2", varnish_page="auto", layout="pages")),
    ("calib", tr("Βαθμονόμηση ύψους"),
     tr("PDF δοκιμής: τετράγωνα 1×…N× περάσματα. Μέτρα το ύψος → µm ανά πέρασμα."),
     {}),
]

DEFAULTS = dict(
    files=[], outdir="", width_cm="8", height_cm="", remove_bg="auto", uv=True, border_mm="3",
    white_passes="1", lpi="", shape="round", mode="am", knockout="", angle="22.5", min_dot_mm="",
    choke_mm="0.15", protect_thin=True, no_white=False, varnish=True, varnish_tint="100",
    varnish_page="auto", emboss="", emboss_levels="6", emboss_from="bright", emboss_ink="white",
    emboss_seal=True, emboss_slope_mm="0", emboss_cut="0", emboss_invert=False, layer_um="20",
    depth_map="", double_sided=False, back_image="", white_name="White", varnish_name="RDG_GLOSS",
    emboss_height_mm="", keep="pdf", dot_gain="0", fmt="pdf",
    roll_cm="60", gap_mm="5", max_len_cm="", rotate=True,
    dpi="300", calib_steps="10", calib_ink="white", mode_key="sticker", layout="single",
    show_adv=False, lang=LANG, garment="dark", spread_mm="0", cut_contour=False, cut_offset_mm="0",
)
NOT_PER_MACHINE = ("show_adv", "lang")

CHOICES = {
    "remove_bg": [("", tr("Όχι (κράτα όλη την εικόνα)")), ("auto", tr("Αυτόματα (χρώμα από τις άκρες)")),
                  ("white", tr("Λευκό φόντο")), ("black", tr("Μαύρο φόντο"))],
    "shape": [("round", tr("Στρογγυλές κουκκίδες")), ("square", tr("Τετράγωνες")), ("diamond", tr("Ρόμβοι")),
              ("line", tr("Γραμμές")), ("cross", tr("Σταυρωτές γραμμές")), ("wave", tr("Κύματα")),
              ("crosswave", tr("Σταυρωτά κύματα"))],
    "dpi": [("300", tr("300 DPI - κανονικό")), ("600", tr("600 DPI - πιο στρογγυλές κουκκίδες")),
            ("720", tr("720 DPI - όπως ο Grando (βαρύ σε μεγάλα)"))],
    "mode": [("am", tr("Κουκκίδες (AM) - προτείνεται")), ("fm", tr("Stochastic FM / blue noise (φωτογραφίες)")),
             ("fs", "Dithering Floyd-Steinberg"),
             ("bayer", "Dithering Bayer"), ("threshold", tr("Χωρίς halftone (κόψιμο 50%)"))],
    "knockout": [("", tr("Όχι")), ("black", tr("Το μαύρο γίνεται διάφανο")), ("white", tr("Το λευκό γίνεται διάφανο"))],
    "varnish_page": [("auto", tr("Αυτόματα")), ("same", tr("Στην ίδια σελίδα με το χρώμα")),
                     ("separate", tr("Σε δική του σελίδα μετά"))],
    "emboss": [("", tr("Χωρίς ανάγλυφο")), ("passes", tr("Περάσματα (πραγματικό ύψος)")),
               ("tint", tr("Ένα πέρασμα με απόχρωση (κυρίως γυαλάδα)"))],
    "emboss_from": [("bright", tr("Ανοιχτό = ψηλό")), ("dark", tr("Σκούρο = ψηλό")),
                    ("detail", tr("Λεπτομέρειες/υφή (φωτογραφίες)")), ("edges", tr("Μόνο περιγράμματα"))],
    "emboss_ink": [("white", tr("Λευκό κάτω από το χρώμα (φθηνότερο)")), ("varnish", tr("Βερνίκι πάνω από το χρώμα"))],
    "calib_ink": [("white", tr("Λευκό")), ("varnish", tr("Βερνίκι"))],
    "garment": [("dark", tr("Σκούρο ύφασμα → λευκό 100%")), ("light", tr("Ανοιχτό ύφασμα → λευκό 70%")),
                ("white", tr("Λευκό ύφασμα → λευκό 50%"))],
    "fmt": [("pdf", "PDF (.pdf)"), ("ai", "Illustrator (.ai)"), ("eps", "EPS (.eps)"),
            ("both", "PDF + Illustrator"), ("pdf+eps", "PDF + EPS")],
    "keep": [("pdf", tr("Μόνο το PDF (δίπλα στην εικόνα)")),
             ("previews", tr("PDF + εικόνες προεπισκόπησης (φάκελος _dtf)")),
             ("all", tr("Όλα: + μάσκες λευκού/βερνικιού/περασμάτων (PNG)"))],
    "layout": [("single", tr("Μία σελίδα με layers (όπως CorelDRAW)")),
               ("pages", tr("Πολλές σελίδες (μία ανά πέρασμα)")),
               ("files", tr("Ξεχωριστό PDF ανά πέρασμα (Flexi «Create layer job»)"))],
}


# Δύο μηχανήματα, εντελώς χωριστά: το καθένα έχει τις δικές του λειτουργίες, καρτέλες και αποθηκευμένες ρυθμίσεις
MACHINES = [
    ("dtf", tr("👕  DTF ρούχα"), tr("Εκτυπωτής DTF με ρολό 60 cm"), ("dtf", "gang")),
    ("uv", "🖨  UV Grando 6090", tr("Flatbed UV: λευκό, χρώμα, βερνίκι, ανάγλυφο"),
     ("sticker", "sticker_relief", "photo_relief", "double", "calib")),
]
MODE_MACHINE = {m: k for k, _t, _d, ms in MACHINES for m in ms}
MACHINE_TITLE = {k: t.split(None, 1)[1] for k, t, _d, _ms in MACHINES}
_UV_TABS = ("basic", "white", "relief", "halftone", "flexi", "ai")
MODE_TABS = {                                    # ποιες καρτέλες φαίνονται σε κάθε λειτουργία
    "dtf": ("basic", "white", "halftone", "flexi", "ai"),
    "gang": ("basic", "white", "sheet", "halftone", "flexi", "ai"),
    "sticker": _UV_TABS, "sticker_relief": _UV_TABS, "photo_relief": _UV_TABS,
    "double": ("basic", "white", "double", "halftone", "flexi", "ai"),
    "calib": ("calib", "flexi", "ai"),
}
# Κρύβονται μέχρι να τσεκάρεις Ρυθμίσεις → «Προχωρημένες ρυθμίσεις»
ADVANCED_ROWS = (tr("Γωνία (°)"), tr("Ανάλυση κουκκίδων"), tr("Μορφή PDF"), tr("Πλαγιές (mm)"), tr("Επίπεδο κάτω από (%)"),
                 tr("Αντιστροφή"), tr("Δικός μου χάρτης ύψους"))

# Ρυθμίσεις που υπάρχουν μόνο για τον UV (Grando): κρύβονται στο «DTF ρούχα» και στο «Φύλλο DTF»
UV_ONLY_ROWS = (tr("Λευκό περίγραμμα (mm)"), tr("Περάσματα λευκού"), tr("UV DTF (αυτοκόλλητο)"), tr("Βερνίκι"),
                tr("Ένταση βερνικιού (%)"), tr("Σελίδα βερνικιού"), tr("Όνομα spot βερνικιού"), tr("Μορφή PDF"),
                tr("Γραμμή κοπής"), tr("Απόσταση κοπής (mm)"))
# …και μόνο για το DTF ρούχων
DTF_ONLY_ROWS = (tr("Χρώμα υφάσματος"), tr("Χρώμα έξω από το λευκό (mm)"))
GARMENT_TINT = {"dark": 100, "light": 70, "white": 50}
MACHINE_MAX_CM = {"uv": (60.0, 90.0)}       # τραπέζι Grando 6090· DTF: πλάτος ρολού − 1 cm (περιθώρια)

SPOT_PRESETS = [
    (tr("RDG_WHITE / RDG_GLOSS (σύστημα Roland)"), "RDG_WHITE", "RDG_GLOSS"),
    ("White / RDG_GLOSS", "White", "RDG_GLOSS"),
    ("Spot1 / Spot2", "Spot1", "Spot2"),
    ("White / Varnish", "White", "Varnish"),
]


class Tooltip:
    def __init__(self, widget, text):
        self.widget, self.text, self.tip = widget, text, None
        widget.bind("<Enter>", self.show)
        widget.bind("<Leave>", self.hide)

    def show(self, _e=None):
        if self.tip or not self.text:
            return
        x = self.widget.winfo_rootx() + 20
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 4
        self.tip = tk.Toplevel(self.widget)
        self.tip.wm_overrideredirect(True)
        self.tip.wm_geometry(f"+{x}+{y}")
        tk.Label(self.tip, text=self.text, justify="left", background="#ffffe0", relief="solid",
                 borderwidth=1, wraplength=380, padx=6, pady=4).pack()

    def hide(self, _e=None):
        if self.tip:
            self.tip.destroy()
            self.tip = None


class QueueWriter:
    """Στέλνει ό,τι τυπώνει η μηχανή στο παράθυρο καταγραφής."""
    def __init__(self, q):
        self.q = q

    def write(self, s):
        if s:
            self.q.put(("log", s))

    def flush(self):
        pass


class App(tk.Tk):
    def __init__(self, initial_files=()):
        super().__init__()
        self.title(f"{APP_NAME} {APP_VERSION} - UV DTF / Flexi")
        self.geometry("1180x780")
        self.minsize(980, 640)
        ico = os.path.join(BASE_DIR, "dtf_studio.ico")
        if os.path.exists(ico):
            try:
                self.iconbitmap(ico)
            except tk.TclError:
                pass
        self.q = queue.Queue()
        self.worker = None
        self.last_result = None
        self.preview_img = None
        self.v = {}
        self.machine_store = {}                  # αποθηκευμένες ρυθμίσεις ανά μηχάνημα
        self._build_vars(self._load_settings())
        self.cur_machine = MODE_MACHINE.get(self.v["mode_key"].get(), "uv")
        self.machine_var = tk.StringVar(value=self.cur_machine)
        self._build_menu()
        self._build_ui()
        for f in initial_files:
            if os.path.isfile(f):
                self._add_path(f)
        self.select_mode(self.v["mode_key"].get(), apply=False)
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.after(100, self._poll)
        self.ai_busy = False
        self.after(500, self.ai_check)

    # ------------------------------------------------------------------ ρυθμίσεις
    def _load_settings(self):
        data = dict(DEFAULTS)
        try:
            with open(SETTINGS_FILE, encoding="utf-8") as f:
                saved = json.load(f)
            data.update({k: v for k, v in saved.items() if k in DEFAULTS and k != "files"})
            store = saved.get("machines")
            if isinstance(store, dict):
                self.machine_store = {m: d for m, d in store.items() if m in MACHINE_TITLE and isinstance(d, dict)}
        except (OSError, ValueError):
            pass
        return data

    def _save_settings(self):
        if getattr(self, "no_save", False):          # αυτοέλεγχος: να μην πειράζει τις ρυθμίσεις του χρήστη
            return
        try:
            os.makedirs(SETTINGS_DIR, exist_ok=True)
            data = {k: var.get() for k, var in self.v.items()}
            self.machine_store[self.cur_machine] = self._snapshot()
            data["machines"] = self.machine_store
            with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
        except OSError:
            pass

    def _build_vars(self, data):
        for k, val in data.items():
            if k == "files":
                continue
            self.v[k] = tk.BooleanVar(value=val) if isinstance(DEFAULTS[k], bool) else tk.StringVar(value=str(val))

    # ------------------------------------------------------------------ μενού
    def _build_menu(self):
        mb = tk.Menu(self)
        m_file = tk.Menu(mb, tearoff=False)
        m_file.add_command(label=tr("Προσθήκη εικόνων…"), accelerator="Ctrl+O", command=self.add_files)
        m_file.add_command(label=tr("Φάκελος εξόδου…"), command=self.pick_outdir)
        m_file.add_separator()
        m_file.add_command(label=tr("Άνοιγμα φακέλου αποτελεσμάτων"), command=self.open_outdir)
        m_file.add_command(label=tr("Άνοιγμα PDF"), command=self.open_pdf)
        m_file.add_separator()
        m_file.add_command(label=tr("Έξοδος"), command=self.on_close)
        mb.add_cascade(label=tr("Αρχείο"), menu=m_file)

        m_mach = tk.Menu(mb, tearoff=False)
        for key, title, _d, _ms in MACHINES:
            m_mach.add_radiobutton(label=title.split(None, 1)[1], variable=self.machine_var, value=key,
                                   command=lambda k=key: self.select_machine(k))
        mb.add_cascade(label=tr("Μηχάνημα"), menu=m_mach)

        self.m_mode = tk.Menu(mb, tearoff=False)        # γεμίζει με τις λειτουργίες του μηχανήματος
        mb.add_cascade(label=tr("Λειτουργία"), menu=self.m_mode)

        m_set = tk.Menu(mb, tearoff=False)
        m_set.add_command(label=tr("Επαναφορά ρυθμίσεων λειτουργίας"), command=lambda: self.select_mode(self.v["mode_key"].get()))
        m_set.add_command(label=tr("Επαναφορά όλων στις αρχικές (αυτό το μηχάνημα)"), command=self.reset_all)
        m_set.add_separator()
        m_set.add_checkbutton(label=tr("Προχωρημένες ρυθμίσεις"), variable=self.v["show_adv"],
                              command=lambda: self.select_mode(self.v["mode_key"].get(), apply=False))
        m_set.add_separator()
        m_set.add_command(label=tr("Ρυθμίσεις AI…"), command=self.ai_settings)
        m_lang = tk.Menu(m_set, tearoff=False)
        for code, name in LANGUAGES.items():
            m_lang.add_radiobutton(label=name, variable=self.v["lang"], value=code, command=self.change_language)
        m_set.add_cascade(label="Language / Γλώσσα", menu=m_lang)
        mb.add_cascade(label=tr("Ρυθμίσεις"), menu=m_set)

        m_help = tk.Menu(mb, tearoff=False)
        m_help.add_command(label=tr("Εγχειρίδιο χρήσης"), accelerator="F1", command=self.open_manual)
        m_help.add_command(label=tr("Οδηγίες (README)"), command=self.open_readme)
        m_help.add_command(label=tr("Σειρά εκτύπωσης"), command=self.show_print_order)
        m_help.add_separator()
        m_help.add_command(label=tr("Αντιγραφή εντολής (γραμμή εντολών)"), command=self.copy_command)
        m_help.add_command(label=tr("Σχετικά"), command=lambda: messagebox.showinfo(
            tr("Σχετικά"), tr('{0} {1}\n\nΠροετοιμασία εικόνων και PDF/AI/EPS για Flexi, για δύο μηχανήματα:\n• DTF ρούχα (ρολό 60 cm): halftone, λευκό με choke, φύλλο σε ρολό.\n• UV Grando 6090: λευκό, χρώμα, βερνίκι, ανάγλυφο, διπλή όψη, βαθμονόμηση.', APP_NAME, APP_VERSION)))
        mb.add_cascade(label=tr("Βοήθεια"), menu=m_help)
        self.config(menu=mb)
        self.bind_all("<Control-o>", lambda e: self.add_files())
        self.bind_all("<F1>", lambda e: self.open_manual())

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        style = ttk.Style(self)
        try:
            style.theme_use("vista")
        except tk.TclError:
            pass
        style.configure("Mode.TRadiobutton", font=("Segoe UI", 10, "bold"))
        style.configure("Machine.Toolbutton", font=("Segoe UI", 11, "bold"), padding=(10, 8), anchor="w")
        style.configure("Run.TButton", font=("Segoe UI", 11, "bold"), padding=8)

        root = ttk.Frame(self, padding=8)
        root.pack(fill="both", expand=True)
        root.columnconfigure(1, weight=1)
        root.columnconfigure(2, weight=1)
        root.rowconfigure(0, weight=1)

        # ---- αριστερά: λειτουργίες
        side = ttk.Frame(root)
        side.grid(row=0, column=0, sticky="nsw", padx=(0, 8))
        mf = ttk.LabelFrame(side, text=tr("Μηχάνημα"), padding=6)
        mf.pack(fill="x")
        for key, title, desc, _ms in MACHINES:
            b = ttk.Radiobutton(mf, text=title, value=key, variable=self.machine_var, style="Machine.Toolbutton",
                                command=lambda k=key: self.select_machine(k))
            b.pack(fill="x", pady=2)
            Tooltip(b, desc)
        left = ttk.LabelFrame(side, text=tr("Τι θέλεις να φτιάξεις;"), padding=8)
        left.pack(fill="both", expand=True, pady=(8, 0))
        self.mode_frames = {}
        for key, title, desc, _p in MODES:
            fr = ttk.Frame(left)
            ttk.Radiobutton(fr, text=title, value=key, variable=self.v["mode_key"],
                            style="Mode.TRadiobutton", command=lambda k=key: self.select_mode(k)).pack(anchor="w")
            ttk.Label(fr, text=desc, wraplength=210, foreground="#555").pack(anchor="w", padx=(22, 0))
            self.mode_frames[key] = fr

        # ---- κέντρο: αρχεία + καρτέλες
        mid = ttk.Frame(root)
        mid.grid(row=0, column=1, sticky="nsew")
        mid.rowconfigure(1, weight=1)
        mid.columnconfigure(0, weight=1)

        ff = ttk.LabelFrame(mid, text=tr("Εικόνες"), padding=6)
        ff.grid(row=0, column=0, sticky="ew")
        ff.columnconfigure(0, weight=1)
        self.file_list = ttk.Treeview(ff, columns=("width", "copies"), height=5, selectmode="extended")
        self.file_list.heading("#0", text=tr("Αρχείο"))
        self.file_list.heading("width", text=tr("Πλάτος cm"))
        self.file_list.heading("copies", text=tr("Τεμάχια"))
        self.file_list.column("#0", width=200, stretch=True)
        self.file_list.column("width", width=80, anchor="center", stretch=False)
        self.file_list.column("copies", width=70, anchor="center", stretch=False)
        self.file_list.grid(row=0, column=0, rowspan=4, sticky="nsew")
        self.file_list.bind("<Double-1>", self._edit_file_row)
        self.paths = {}                                    # iid → πλήρης διαδρομή
        Tooltip(self.file_list, tr("Διπλό κλικ σε μια γραμμή: πλάτος (cm) και τεμάχια για το συγκεκριμένο σχέδιο. "
                                "Κενό πλάτος = το «Πλάτος εκτύπωσης» της καρτέλας Βασικά. Τα τεμάχια μετράνε "
                                "μόνο στο «Φύλλο DTF»."))
        ttk.Button(ff, text=tr("Προσθήκη…"), command=self.add_files).grid(row=0, column=1, sticky="ew", padx=(6, 0))
        ttk.Button(ff, text=tr("Αφαίρεση"), command=self.remove_files).grid(row=1, column=1, sticky="ew", padx=(6, 0))
        ttk.Button(ff, text=tr("Καθάρισμα"), command=self.clear_files).grid(
            row=2, column=1, sticky="ew", padx=(6, 0))
        self.ai_btn = ttk.Button(ff, text=tr("✨ Πρότεινε\nρυθμίσεις"), command=self.ai_suggest)
        self.ai_btn.grid(row=3, column=1, sticky="new", padx=(6, 0), pady=(4, 0))
        self.ai_btn.state(["disabled"])
        self.ai_msg = tk.StringVar(value=tr("AI: έλεγχος…"))
        self.ai_tip = Tooltip(self.ai_btn, tr("Το AI κοιτάζει την επιλεγμένη εικόνα και προτείνει λειτουργία, φόντο, "
                                           "knockout και halftone, με εξήγηση. Τίποτα δεν αλλάζει χωρίς «Εφαρμογή»."))
        of = ttk.Frame(ff)
        of.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        of.columnconfigure(1, weight=1)
        ttk.Label(of, text=tr("Φάκελος εξόδου:")).grid(row=0, column=0)
        ttk.Entry(of, textvariable=self.v["outdir"]).grid(row=0, column=1, sticky="ew", padx=4)
        ttk.Button(of, text="…", width=3, command=self.pick_outdir).grid(row=0, column=2)
        Tooltip(of, tr("Άδειο = δίπλα σε κάθε εικόνα (με «μόνο PDF») ή σε φάκελο <όνομα>_dtf"))
        ttk.Label(of, text=tr("Αποθήκευση:")).grid(row=1, column=0, sticky="w", pady=(4, 0))
        keep_cb = self._combo(of, "keep", 46)
        keep_cb.grid(row=1, column=1, columnspan=2, sticky="w", padx=4, pady=(4, 0))
        Tooltip(keep_cb, tr("Τι αρχεία μένουν στον υπολογιστή σου. Οι προεπισκοπήσεις φαίνονται πάντα δεξιά "
                         "στην εφαρμογή (από προσωρινό φάκελο), όποια επιλογή κι αν διαλέξεις."))
        ttk.Label(of, text=tr("Μορφή αρχείου:")).grid(row=2, column=0, sticky="w", pady=(4, 0))
        fmt_cb = self._combo(of, "fmt", 46)
        fmt_cb.grid(row=2, column=1, columnspan=2, sticky="w", padx=4, pady=(4, 0))
        Tooltip(fmt_cb, tr("Illustrator (.ai): για το RIP του DTF ή για άνοιγμα στο Illustrator. Ίδιο περιεχόμενο με το "
                        "PDF (χρώμα + λευκό + βερνίκι ως spot, overprint, layers), όπως τα σημερινά .ai του Illustrator."))
        ai_lbl = ttk.Label(ff, textvariable=self.ai_msg, foreground="#555", cursor="hand2")
        ai_lbl.grid(row=5, column=0, columnspan=2, sticky="w", pady=(4, 0))
        ai_lbl.bind("<Button-1>", lambda e: self.ai_settings())
        Tooltip(ai_lbl, tr("Κλικ: Ρυθμίσεις AI (Ollama τοπικά, 9router ή άλλο OpenAI-συμβατό)."))

        self.nb = ttk.Notebook(mid)
        self.nb.grid(row=1, column=0, sticky="nsew", pady=(8, 0))
        self.tabs, self.tab_pages = {}, {}
        self.row_parts = {}
        for key, title in [("basic", tr("Βασικά")), ("white", tr("Λευκό & βερνίκι")), ("relief", tr("Ανάγλυφο")),
                           ("double", tr("Διπλής όψης")), ("sheet", tr("Φύλλο")), ("halftone", "Halftone"), ("flexi", "Flexi"),
                           ("calib", tr("Βαθμονόμηση")), ("ai", tr("AI βοηθός"))]:
            page, fr = self._scroll_page(self.nb)
            fr.columnconfigure(1, weight=1)
            self.nb.add(page, text=title)
            self.tabs[key] = fr                  # εδώ μπαίνουν οι ρυθμίσεις
            self.tab_pages[key] = page           # η σελίδα του notebook (για επιλογή/κλείδωμα)
        self._fill_tabs()
        self._build_ai_tab(self.tabs["ai"])

        bot = ttk.Frame(mid)
        bot.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        bot.columnconfigure(1, weight=1)
        self.run_btn = ttk.Button(bot, text=tr("▶  Δημιουργία PDF"), style="Run.TButton", command=self.start)
        self.run_btn.grid(row=0, column=0, padx=(0, 8))
        self.progress = ttk.Progressbar(bot, mode="determinate")
        self.progress.grid(row=0, column=1, sticky="ew")
        self.status = ttk.Label(bot, text=tr("Έτοιμο"))
        self.status.grid(row=1, column=0, columnspan=2, sticky="w", pady=(4, 0))

        lf = ttk.LabelFrame(mid, text=tr("Καταγραφή"), padding=4)
        lf.grid(row=3, column=0, sticky="nsew", pady=(6, 0))
        mid.rowconfigure(3, weight=0)          # ο επιπλέον χώρος πάει στις καρτέλες ρυθμίσεων
        self.log = tk.Text(lf, height=7, wrap="word", font=("Consolas", 9), state="disabled")
        sb = ttk.Scrollbar(lf, command=self.log.yview)
        self.log.configure(yscrollcommand=sb.set)
        self.log.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.log.tag_configure("warn", foreground="#b35c00")
        self.log.tag_configure("err", foreground="#c00000")
        self.log.tag_configure("ok", foreground="#1a7f1a")

        # ---- δεξιά: προεπισκόπηση
        right = ttk.LabelFrame(root, text=tr("Προεπισκόπηση"), padding=6)
        right.grid(row=0, column=2, sticky="nsew", padx=(8, 0))
        right.rowconfigure(1, weight=1)
        right.columnconfigure(0, weight=1)
        self.prev_choice = ttk.Combobox(right, state="readonly", values=[])
        self.prev_choice.grid(row=0, column=0, sticky="ew")
        self.prev_choice.bind("<<ComboboxSelected>>", lambda e: self.show_preview())
        self.canvas = tk.Canvas(right, background="#d9d9d9", highlightthickness=0)
        self.canvas.grid(row=1, column=0, sticky="nsew", pady=6)
        self.canvas.bind("<Configure>", lambda e: self.show_preview())
        pb = ttk.Frame(right)
        pb.grid(row=2, column=0, sticky="ew")
        ttk.Button(pb, text=tr("Άνοιγμα φακέλου"), command=self.open_outdir).pack(side="left", expand=True, fill="x")
        ttk.Button(pb, text=tr("Άνοιγμα PDF"), command=self.open_pdf).pack(side="left", expand=True, fill="x", padx=(6, 0))

    def _scroll_page(self, parent):
        """Σελίδα καρτέλας που κυλάει (ροδέλα/μπάρα) όταν οι ρυθμίσεις δεν χωράνε, π.χ. σε μικρή οθόνη laptop."""
        page = ttk.Frame(parent)
        page.rowconfigure(0, weight=1)
        page.columnconfigure(0, weight=1)
        bg = ttk.Style(self).lookup("TFrame", "background") or self.cget("background")
        cv = tk.Canvas(page, highlightthickness=0, borderwidth=0, background=bg)
        sb = ttk.Scrollbar(page, orient="vertical", command=cv.yview)
        inner = ttk.Frame(cv, padding=10)
        win = cv.create_window((0, 0), window=inner, anchor="nw")
        cv.configure(yscrollcommand=sb.set)
        cv.grid(row=0, column=0, sticky="nsew")

        def relayout(_e=None):
            cv.configure(scrollregion=(0, 0, inner.winfo_reqwidth(), inner.winfo_reqheight()))
            cv.itemconfigure(win, width=cv.winfo_width())
            if inner.winfo_reqheight() > cv.winfo_height() + 10:   # +10: το κάτω περιθώριο δεν μετράει
                sb.grid(row=0, column=1, sticky="ns")       # μπάρα μόνο όταν χρειάζεται
            else:
                sb.grid_remove()
                cv.yview_moveto(0)
        inner.bind("<Configure>", relayout)
        cv.bind("<Configure>", relayout)

        def wheel(e):
            if inner.winfo_reqheight() > cv.winfo_height() + 1:
                cv.yview_scroll(int(-e.delta / 120) or (-1 if e.delta > 0 else 1), "units")
        page.bind("<Enter>", lambda e: self.bind_all("<MouseWheel>", wheel))
        page.bind("<Leave>", lambda e: self.unbind_all("<MouseWheel>"))
        return page, inner

    # helpers για τα πεδία
    def _row(self, tab, r, label, widget, hint=""):
        lbl = ttk.Label(tab, text=label)
        lbl.grid(row=r, column=0, sticky="w", pady=2, padx=(0, 10))
        widget.grid(row=r, column=1, sticky="w", pady=2)
        parts = [lbl, widget]
        if hint:
            Tooltip(widget, hint)
            info = ttk.Label(tab, text="ⓘ", foreground="#3a6ea5")
            info.grid(row=r, column=2, sticky="w")
            Tooltip(info, hint)
            parts.append(info)
        self.row_parts.setdefault(label, []).extend(parts)   # για κρύψιμο ανά λειτουργία

    def _entry(self, tab, key, width=10):
        return ttk.Entry(tab, textvariable=self.v[key], width=width)

    def _combo(self, tab, key, width=40):
        labels = [lab for _v, lab in CHOICES[key]]
        cb = ttk.Combobox(tab, values=labels, state="readonly", width=width)
        var = self.v[key]

        def sync_from_var(*_):
            for val, lab in CHOICES[key]:
                if val == var.get():
                    cb.set(lab)
                    return
            cb.set(labels[0])

        def sync_to_var(_e=None):
            for val, lab in CHOICES[key]:
                if lab == cb.get():
                    var.set(val)
        cb.bind("<<ComboboxSelected>>", sync_to_var)
        var.trace_add("write", sync_from_var)
        sync_from_var()
        return cb

    def _check(self, tab, key, text):
        return ttk.Checkbutton(tab, text=text, variable=self.v[key])

    def _file_field(self, tab, key, title):
        fr = ttk.Frame(tab)
        ttk.Entry(fr, textvariable=self.v[key], width=28).pack(side="left")
        ttk.Button(fr, text="…", width=3, command=lambda: self._pick_into(key, title)).pack(side="left", padx=2)
        ttk.Button(fr, text="✕", width=3, command=lambda: self.v[key].set("")).pack(side="left")
        return fr

    def _pick_into(self, key, title):
        f = filedialog.askopenfilename(title=title, filetypes=IMG_TYPES)
        if f:
            self.v[key].set(f)

    def _fill_tabs(self):
        t = self.tabs["basic"]
        self._row(t, 0, tr("Πλάτος εκτύπωσης (cm)"), self._entry(t, "width_cm"),
                  tr("Τελικό πλάτος. Άφησέ το άδειο για να κρατήσεις το μέγεθος του αρχείου (ή βάλε ύψος)."))
        self._row(t, 1, tr("ή ύψος (cm)"), self._entry(t, "height_cm"), tr("Χρησιμοποιείται μόνο αν το πλάτος είναι άδειο."))
        self._row(t, 2, tr("Αφαίρεση φόντου"), self._combo(t, "remove_bg"),
                  tr("Βγάζει το μονόχρωμο φόντο (π.χ. το ψεύτικο διάφανο του ChatGPT). Για φωτογραφίες: Όχι."))
        self._row(t, 3, tr("Λευκό περίγραμμα (mm)"), self._entry(t, "border_mm"),
                  tr("Αυτοκόλλητα: 3-5 mm. 0 = χωρίς περίγραμμα."))
        self._row(t, 4, tr("Περάσματα λευκού"), self._entry(t, "white_passes"),
                  tr("2-3 = πιο αδιαφανές λευκό σε σκούρα/διάφανα. Τα επιπλέον μπαίνουν σε σελίδες πριν το χρώμα."))
        self._row(t, 5, tr("UV DTF (αυτοκόλλητο)"), self._check(t, "uv", tr("πιο ψιλές κουκκίδες, βερνίκι")),
                  tr("Ψιλότερο halftone (55 LPI) και μικρότερες κουκκίδες για αυτοκόλλητα."))
        self._row(t, 7, tr("Χρώμα υφάσματος"), self._combo(t, "garment", 34),
                  tr("Πόσο λευκό μπαίνει κάτω από το χρώμα. Σε ανοιχτά/λευκά ρούχα αρκεί λιγότερο: πιο μαλακό "
                  "τύπωμα και οικονομία στο λευκό μελάνι (το πιο ακριβό). Σε σκούρα ρούχα: 100%."))
        self._row(t, 8, tr("Γραμμή κοπής"), self._check(t, "cut_contour", tr("για plotter (spot «CutContour»)")),
                  tr("Διανυσματική γραμμή γύρω από το αυτοκόλλητο/σχέδιο, στο δικό της layer. Το Flexi τη "
                  "βλέπει ως κοπή (όπως από Illustrator/CorelDRAW). Φαίνεται ματζέντα στην προεπισκόπηση."))
        self._row(t, 9, tr("Απόσταση κοπής (mm)"), self._entry(t, "cut_offset_mm"),
                  tr("0 = ακριβώς στην άκρη του λευκού. Αρνητικό (π.χ. -0.3) = λίγο μέσα, για να μη μένει "
                  "διάφανο film αν το κόψιμο μετατοπιστεί. Θετικό = πιο έξω."))
        self._row(t, 6, "Knockout", self._combo(t, "knockout"),
                  tr("Ρούχα: το χρώμα του υφάσματος γίνεται διάφανο (λιγότερο μελάνι, πιο απαλό)."))

        t = self.tabs["white"]
        self._row(t, 0, tr("Choke λευκού (mm)"), self._entry(t, "choke_mm"),
                  tr("Πόσο μικραίνει το λευκό για να μη φαίνεται λευκό περίγραμμα. Προτείνεται 0.15."))
        self._row(t, 1, tr("Λεπτές γραμμές"), self._check(t, "protect_thin", tr("κράτα λευκό κάτω από λεπτές γραμμές/μικρά γράμματα")),
                  tr("Αλλιώς το choke σβήνει το λευκό σε γραμμές < ~0.3 mm και βγαίνουν διάφανες."))
        self._row(t, 2, tr("Χωρίς λευκό"), self._check(t, "no_white", tr("μόνο σε λευκή επιφάνεια")))
        self._row(t, 6, tr("Χρώμα έξω από το λευκό (mm)"), self._entry(t, "spread_mm"),
                  tr("Spread: το χρώμα βγαίνει λίγο έξω από τις συμπαγείς άκρες, ενώ το λευκό μένει στη θέση του. "
                  "Αν το film/η κεφαλή μετατοπιστεί λίγο, δεν φαίνεται λευκή γραμμή. 0.1-0.2 mm, μαζί με το choke. "
                  "0 = όχι. Οι κουκκίδες halftone δεν αλλάζουν."))
        self._row(t, 3, tr("Βερνίκι"), self._check(t, "varnish", tr("βάλε βερνίκι σε όλο το σχέδιο")))
        self._row(t, 4, tr("Ένταση βερνικιού (%)"), self._entry(t, "varnish_tint"), tr("100 = πλήρες, 50 = ημι-γυαλάδα."))
        self._row(t, 5, tr("Σελίδα βερνικιού"), self._combo(t, "varnish_page"),
                  tr("Αυτόματα: χωριστή σελίδα στο ανάγλυφο/διπλή όψη, ίδια στα απλά. Στον Grando χρώμα και "
                  "βερνίκι είναι στην ίδια κεφαλή."))

        t = self.tabs["relief"]
        self._row(t, 0, tr("Ανάγλυφο"), self._combo(t, "emboss"))
        self._row(t, 1, tr("Περάσματα (επίπεδα)"), self._entry(t, "emboss_levels"),
                  tr("Περισσότερα = πιο ψηλό. Δες την κάλυψη ανά πέρασμα στην καταγραφή."))
        self._row(t, 2, tr("ή μέγιστο ύψος (mm)"), self._entry(t, "emboss_height_mm"),
                  tr("Αν το συμπληρώσεις, τα περάσματα βγαίνουν αυτόματα = ύψος ÷ πάχος περάσματος. "
                  "Συνήθως 0.1-1 mm. Πάνω από ~1.5 mm κίνδυνος ραγίσματος/χτυπήματος κεφαλής."))
        self._row(t, 3, tr("Πάχος περάσματος (µm)"), self._entry(t, "layer_um"),
                  tr("Πόσο ανεβαίνει ένα πέρασμα. Μέτρησέ το με τη Βαθμονόμηση."))
        self._row(t, 4, tr("Από πού το ύψος"), self._combo(t, "emboss_from"))
        self._row(t, 5, tr("Μελάνι ανάγλυφου"), self._combo(t, "emboss_ink"))
        self._row(t, 6, tr("Σφράγισμα"), self._check(t, "emboss_seal", tr("βερνίκι παντού στο τέλος (λείο, γυαλιστερό)")))
        self._row(t, 7, tr("Πλαγιές (mm)"), self._entry(t, "emboss_slope_mm"),
                  tr("Κάθε ψηλότερο πέρασμα μικραίνει τόσο → ομαλές πλαγιές. Π.χ. 0.05-0.15."))
        self._row(t, 8, tr("Επίπεδο κάτω από (%)"), self._entry(t, "emboss_cut"),
                  tr("Οι χαμηλοί τόνοι μένουν επίπεδοι → λιγότερο μελάνι. Π.χ. 10-20."))
        self._row(t, 9, tr("Αντιστροφή"), self._check(t, "emboss_invert", tr("σηκώνεται το αντίθετο")))
        self._row(t, 10, tr("Δικός μου χάρτης ύψους"), self._file_field(t, "depth_map", tr("Χάρτης ύψους (άσπρο = ψηλό)")))

        t = self.tabs["double"]
        self._row(t, 0, tr("Διπλής όψης"), self._check(t, "double_sided", tr("ενεργό")))
        self._row(t, 1, tr("Πίσω εικόνα"), self._file_field(t, "back_image", tr("Εικόνα πίσω όψης")),
                  tr("Άδειο = ίδια εικόνα και στις δύο όψεις. Τυπώνεται αυτόματα καθρεφτισμένη."))

        t = self.tabs["sheet"]
        self._row(t, 0, tr("Πλάτος ρολού (cm)"), self._entry(t, "roll_cm"), tr("Ο εκτυπωτής DTF ρούχων: 60 cm."))
        self._row(t, 1, tr("Κενό ανάμεσα (mm)"), self._entry(t, "gap_mm"), tr("Απόσταση ανάμεσα στα κομμάτια για κόψιμο. 5 mm."))
        self._row(t, 2, tr("Μέγιστο μήκος (cm)"), self._entry(t, "max_len_cm"),
                  tr("Κενό = ένα φύλλο όσο χρειαστεί. Αλλιώς, όταν γεμίσει, ξεκινά νέο φύλλο (νέα σελίδα)."))
        self._row(t, 3, tr("Περιστροφή 90°"), self._check(t, "rotate", tr("επιτρέπεται, όπου χωράει καλύτερα")))
        ttk.Label(t, foreground="#555", wraplength=480, justify="left", text=(
            tr("Πλάτος και τεμάχια για κάθε σχέδιο: διπλό κλικ στη γραμμή του στη λίστα «Εικόνες». "
            "Κάθε σχέδιο γίνεται halftone + λευκό όπως στο «DTF ρούχα» και τοποθετείται με βάση το σχήμα του. "
            "Βγαίνει ένα PDF (ή AI) με Color + λευκό spot σε overprint, για το Flexi. Η καταγραφή δείχνει το μήκος film."))
        ).grid(row=4, column=0, columnspan=3, sticky="w", pady=(10, 0))

        t = self.tabs["halftone"]
        self._row(t, 0, tr("Τρόπος"), self._combo(t, "mode"))
        self._row(t, 1, tr("Σχήμα"), self._combo(t, "shape"))
        self._row(t, 2, "LPI", self._entry(t, "lpi"), tr("Άδειο = αυτόματα (35 ρούχα, 55 UV DTF). Μικρό = μεγάλες κουκκίδες."))
        self._row(t, 3, tr("Γωνία (°)"), self._entry(t, "angle"))
        self._row(t, 4, tr("Ελάχ. κουκκίδα (mm)"), self._entry(t, "min_dot_mm"),
                  tr("Άδειο = αυτόματα (0.25 ρούχα, 0.2 UV DTF). Μικρότερες σβήνονται. Στο FM = μέγεθος κουκκίδας."))
        self._row(t, 5, "Dot gain (%)", self._entry(t, "dot_gain"),
                  tr("Η κουκκίδα «φουσκώνει» στο film/UV και τα fades σκουραίνουν. Π.χ. 10-15 λεπταίνει τις κουκκίδες "
                  "ώστε να τυπωθούν σωστά. 0 = καμία αντιστάθμιση. Βρες την τιμή με μια δοκιμή διαβάθμισης."))
        self._row(t, 6, tr("Ανάλυση κουκκίδων"), self._combo(t, "dpi", 40),
                  tr("600/720 DPI = πιο στρογγυλές, καθαρές κουκκίδες (ο Grando τυπώνει 720+). Σε μεγάλα μεγέθη "
                  "μειώνεται αυτόματα για να μη γεμίσει η μνήμη."))

        t = self.tabs["flexi"]
        preset = ttk.Combobox(t, state="readonly", width=40, values=[lab for lab, _w, _v in SPOT_PRESETS])
        preset.set(tr("Διάλεξε έτοιμο ζευγάρι…"))

        def apply_preset(_e=None):
            for lab, wn, vn in SPOT_PRESETS:
                if lab == preset.get():
                    self.v["white_name"].set(wn)
                    self.v["varnish_name"].set(vn)
        preset.bind("<<ComboboxSelected>>", apply_preset)
        self._row(t, 0, tr("Έτοιμα ονόματα spot"), preset,
                  tr("RDG_WHITE/RDG_GLOSS = σύστημα Roland (το βερνίκι του PDF σου ήταν RDG_GLOSS). "
                  "Spot1/Spot2 = πολλά RIP (Onyx, Oce). Σε κάθε περίπτωση, στο Flexi αντιστοιχίζεις με "
                  "«Use Printer Spot Colors»."))
        self._row(t, 1, tr("Όνομα spot λευκού"), self._entry(t, "white_name", 20),
                  tr("Ίδιο με του Flexi, ή αντιστοίχισέ το εκεί. Χωρίς κενά: ένα κενό αρκεί για να μην τυπωθεί."))
        self._row(t, 2, tr("Όνομα spot βερνικιού"), self._entry(t, "varnish_name", 20),
                  tr("Στο PDF του Grando που τύπωσε σωστά: RDG_GLOSS."))
        self._row(t, 4, tr("Μορφή PDF"), self._combo(t, "layout"),
                  tr("Μία σελίδα: Color + λευκό + βερνίκι ως layers, όπως το PDF από CorelDRAW που τύπωσε σωστά. "
                  "Το ανάγλυφο μπαίνει ως απόχρωση (100% = N περάσματα) και τα περάσματα τα ορίζεις στο Flexi. "
                  "Πολλές σελίδες: μία σελίδα ανά πέρασμα. Ξεχωριστά αρχεία: ένα PDF ανά πέρασμα, αριθμημένα, "
                  "για το «Create layer job» του Flexi 21+. Η διπλή όψη δεν χωράει σε μία σελίδα."))
        ttk.Label(t, foreground="#a33", wraplength=470, justify="left", text=(
            tr("Στο Flexi «RIP & Print»: ΞΕΤΣΕΚΑΡΕ «Ignore overprint», τσέκαρε «Use Printer Spot Colors» "
            "(αντιστοίχισε τα παραπάνω ονόματα σε Λευκό/Βερνίκι) και διάλεξε color mode με λευκό/βερνίκι "
            "(π.χ. CMYKWV). Αλλιώς το λευκό/βερνίκι μπορεί να μην τυπωθεί ή να σβήσει το χρώμα."))).grid(
            row=5, column=0, columnspan=3, sticky="w", pady=(12, 0))

        t = self.tabs["calib"]
        ttk.Label(t, text=tr("Φτιάχνει PDF με τετράγωνα 1×…N× περάσματα και γραμμές 0.2-1.5 mm.\n"
                          "Τύπωσέ το, μέτρα το ψηλότερο τετράγωνο, αφαίρεσε το υπόστρωμα και διαίρεσε με N\n"
                          "→ αυτό είναι το «Πάχος περάσματος (µm)» της καρτέλας Ανάγλυφο."),
                  foreground="#555").grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 8))
        self._row(t, 1, tr("Βήματα"), self._entry(t, "calib_steps"))
        self._row(t, 2, tr("Μελάνι"), self._combo(t, "calib_ink", 20))

    # ------------------------------------------------------------------ AI βοηθός (ίδιες ρυθμίσεις με «Πρότεινε ρυθμίσεις»)
    def _build_ai_tab(self, t):
        self.ai_with_image = tk.BooleanVar(value=False)
        self.ai_src_info = tk.StringVar(value="")
        top = ttk.Frame(t)
        ttk.Label(top, textvariable=self.ai_src_info).pack(side="left")
        ttk.Button(top, text=tr("Ρυθμίσεις AI…"), command=self._ai_settings_from_tab).pack(side="left", padx=(10, 0))
        top.grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 8))
        Tooltip(top, tr("Οι ίδιες ρυθμίσεις με το «✨ Πρότεινε ρυθμίσεις»: Ollama (τοπικά, ιδιωτικό) ή 9router "
                     "(Claude, Gemini, GLM κ.ά. με τους λογαριασμούς σου - η ερώτηση/εικόνα πάει σε αυτόν τον πάροχο)."))
        ttk.Label(t, text=tr("Ερώτηση στον βοηθό:")).grid(row=1, column=0, columnspan=3, sticky="w")
        self.ai_q = tk.Text(t, height=3, width=60, wrap="word", font=("Segoe UI", 10))
        self.ai_q.grid(row=2, column=0, columnspan=3, sticky="ew")
        qb = ttk.Frame(t)
        self.ai_ask_btn = ttk.Button(qb, text=tr("Ρώτα"), command=self.ai_ask)
        self.ai_ask_btn.pack(side="left")
        ttk.Checkbutton(qb, text=tr("μαζί με την επιλεγμένη εικόνα"), variable=self.ai_with_image).pack(side="left", padx=8)
        self.ai_status = ttk.Label(qb, text="", foreground="#555")
        self.ai_status.pack(side="left", padx=8)
        qb.grid(row=3, column=0, columnspan=3, sticky="w", pady=4)
        self.ai_a = tk.Text(t, height=10, width=60, wrap="word", font=("Segoe UI", 10), state="disabled",
                            background="#f7f7f7")
        self.ai_a.grid(row=4, column=0, columnspan=3, sticky="ew")
        ttk.Label(t, foreground="#555", wraplength=480, justify="left", text=(
            tr("Ρωτάς στα ελληνικά για ρυθμίσεις, Flexi και εκτύπωση. Ο βοηθός μπορεί να κάνει λάθος: έλεγξε ό,τι "
            "προτείνει με μια δοκιμή. Τα μικρά τοπικά μοντέλα (Ollama) είναι αργά και με μέτρια ελληνικά· μέσω "
            "9router (π.χ. Claude, Gemini) οι απαντήσεις είναι πολύ καλύτερες. Εγκατάσταση: Εγκατάσταση_AI.bat."))).grid(
            row=5, column=0, columnspan=3, sticky="w", pady=(8, 0))
        self._ai_refresh_info()

    def _ai_refresh_info(self):
        try:
            import ai_assistant
            src, model = ai_assistant.current()
            self.ai_src_info.set(tr('Πάροχος: {0} · μοντέλο: {1}', src, model or tr('(δεν έχει οριστεί)')))
        except Exception as ex:  # noqa: BLE001
            self.ai_src_info.set(f"AI: {ex}")

    def _ai_settings_from_tab(self):
        self.ai_settings()
        dlg = self.grab_current()
        if dlg is not None:                     # ξαναδιάβασε τη ρύθμιση όταν κλείσει το παράθυρο
            dlg.bind("<Destroy>", lambda e: self.after(100, self._ai_refresh_info), add="+")

    def ai_ask(self):
        q = self.ai_q.get("1.0", "end").strip()
        if not q:
            return
        img = None
        if self.ai_with_image.get():
            sel = self.file_list.selection() or self.file_list.get_children()[:1]
            img = self.paths.get(sel[0]) if sel else None
            if not img:
                messagebox.showinfo(tr("AI βοηθός"), tr("Δεν υπάρχει εικόνα στη λίστα."))
                return
        self._ai_refresh_info()
        self.ai_status.configure(text=tr("Σκέφτεται… (η πρώτη ερώτηση θέλει περισσότερο χρόνο)"))
        self.ai_ask_btn.state(["disabled"])

        def work():
            try:
                import ai_assistant
                ans, err = ai_assistant.chat(q, img), None
            except Exception as ex:  # noqa: BLE001
                ans, err = None, str(ex)
            self.after(0, lambda: done(ans, err))

        def done(ans, err):
            self.ai_ask_btn.state(["!disabled"])
            self.ai_a.configure(state="normal")
            self.ai_a.delete("1.0", "end")
            self.ai_a.insert("end", f"✖ {err}" if err else (ans or tr("(κενή απάντηση)")))
            self.ai_a.configure(state="disabled")
            self.ai_status.configure(text=tr("✖ σφάλμα") if err else "")
        threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------------------------ ενέργειες
    # ---- μηχανήματα: κάθε ένα κρατάει τις δικές του ρυθμίσεις (spot, LPI, choke, φάκελος, μορφή…)
    def _snapshot(self):
        return {k: var.get() for k, var in self.v.items() if k not in NOT_PER_MACHINE}

    def _restore(self, data):
        for k, val in data.items():
            if k in self.v and k in DEFAULTS and k not in NOT_PER_MACHINE:
                try:
                    self.v[k].set(bool(val) if isinstance(DEFAULTS[k], bool) else str(val))
                except tk.TclError:
                    pass

    def _enter_machine(self, m):
        """Φυλάει τις ρυθμίσεις του τωρινού μηχανήματος και φορτώνει του άλλου (ή τις αρχικές την 1η φορά)."""
        if m == self.cur_machine:
            return
        self.machine_store[self.cur_machine] = self._snapshot()
        self.cur_machine = m
        snap = self.machine_store.get(m)
        if snap:
            self._restore(snap)
        else:
            self._restore({k: val for k, val in DEFAULTS.items() if k not in ("outdir", "files")})

    def select_machine(self, m):
        if m == self.cur_machine:
            return
        snap = self.machine_store.get(m) or {}
        key = snap.get("mode_key")
        if MODE_MACHINE.get(key) != m:
            key = next(ms for k, _t, _d, ms in MACHINES if k == m)[0]
        self.select_mode(key, apply=not snap)

    def select_mode(self, key, apply=True):
        if key not in MODE_MACHINE:
            key = "sticker"
        machine = MODE_MACHINE[key]
        self._enter_machine(machine)
        self.machine_var.set(machine)
        self.v["mode_key"].set(key)
        for k, _t, _d, preset in MODES:
            if k == key and apply:
                for name, val in preset.items():
                    self.v[name].set(val)
        dtf_mode = machine == "dtf"
        self.title(f"{APP_NAME} {APP_VERSION} - {MACHINE_TITLE[machine]}")
        # αριστερά και στο μενού: μόνο οι λειτουργίες αυτού του μηχανήματος
        my_modes = [k for k, _t, _d, _p in MODES if MODE_MACHINE[k] == machine]
        for fr in self.mode_frames.values():
            fr.pack_forget()
        for k in my_modes:
            self.mode_frames[k].pack(anchor="w", fill="x", pady=(8, 0))
        self.m_mode.delete(0, "end")
        for k, title, _d, _p in MODES:
            if k in my_modes:
                self.m_mode.add_radiobutton(label=title, variable=self.v["mode_key"], value=k,
                                            command=lambda kk=k: self.select_mode(kk))
        # καρτέλες: μόνο όσες χρειάζεται η λειτουργία
        shown = MODE_TABS[key]
        for t, page in self.tab_pages.items():
            if t in shown:
                self.nb.add(page)
                self.nb.tab(page, state="normal")
            else:
                self.nb.hide(page)
        self.nb.tab(self.tab_pages["white"], text=tr("Λευκό") if dtf_mode else tr("Λευκό & βερνίκι"))
        adv = self.v["show_adv"].get()
        for label, parts in self.row_parts.items():
            hide = ((dtf_mode and label in UV_ONLY_ROWS) or (not dtf_mode and label in DTF_ONLY_ROWS)
                    or (not adv and label in ADVANCED_ROWS))
            for w in parts:
                w.grid_remove() if hide else w.grid()
        if key == "calib":
            self.nb.select(self.tab_pages["calib"])
            self.run_btn.configure(text=tr("▶  Δημιουργία PDF δοκιμής"))
        else:
            self.run_btn.configure(text=tr("▶  Δημιουργία PDF"))
            if key in ("sticker_relief", "photo_relief"):
                self.nb.select(self.tab_pages["relief"])
            elif key == "double":
                self.nb.select(self.tab_pages["double"])
            elif key == "gang":
                self.nb.select(self.tab_pages["sheet"])
            elif apply or str(self.nb.select()) not in [str(self.tab_pages[t]) for t in shown]:
                self.nb.select(self.tab_pages["basic"])

    def reset_all(self):
        m = self.cur_machine
        if messagebox.askyesno(tr("Επαναφορά"), tr('Να γυρίσουν όλες οι ρυθμίσεις του «{0}» στις αρχικές;', MACHINE_TITLE[m])):
            self._restore({k: val for k, val in DEFAULTS.items() if k != "files"})
            self.select_mode(next(ms for k, _t, _d, ms in MACHINES if k == m)[0])

    def _add_path(self, f, width="", copies=1):
        # στο «Φύλλο DTF» επιτρέπεται το ίδιο σχέδιο ξανά (π.χ. 28 cm για πλάτη και 9 cm για στήθος)
        if f in self.paths.values() and self.v["mode_key"].get() != "gang":
            return
        iid = self.file_list.insert("", "end", text=os.path.basename(f), values=(width, copies))
        self.paths[iid] = f

    def files(self):
        return [self.paths[i] for i in self.file_list.get_children()]

    def file_rows(self):
        """[(διαδρομή, πλάτος_cm ή None, τεμάχια)]"""
        rows = []
        for i in self.file_list.get_children():
            w, n = self.file_list.item(i, "values")
            w = str(w).strip().replace(",", ".")
            rows.append((self.paths[i], float(w) if w else None, max(1, int(n or 1))))
        return rows

    def add_files(self):
        for f in filedialog.askopenfilenames(title=tr("Διάλεξε εικόνες"), filetypes=IMG_TYPES):
            self._add_path(f)

    def remove_files(self):
        for i in self.file_list.selection():
            self.file_list.delete(i)
            self.paths.pop(i, None)

    def clear_files(self):
        for i in self.file_list.get_children():
            self.file_list.delete(i)
        self.paths.clear()

    def _edit_file_row(self, event=None):
        iid = self.file_list.identify_row(event.y) if event else (self.file_list.selection() or [None])[0]
        if not iid:
            return
        w0, n0 = self.file_list.item(iid, "values")
        dlg = tk.Toplevel(self)
        dlg.title(os.path.basename(self.paths[iid]))
        dlg.transient(self)
        dlg.resizable(False, False)
        wv, nv = tk.StringVar(value=w0), tk.StringVar(value=n0)
        ttk.Label(dlg, text=tr("Πλάτος εκτύπωσης (cm), κενό = όπως στα Βασικά:")).grid(row=0, column=0, sticky="w", padx=10, pady=(10, 2))
        ttk.Entry(dlg, textvariable=wv, width=10).grid(row=0, column=1, padx=10, pady=(10, 2))
        ttk.Label(dlg, text=tr("Τεμάχια (για το Φύλλο DTF):")).grid(row=1, column=0, sticky="w", padx=10, pady=2)
        ttk.Entry(dlg, textvariable=nv, width=10).grid(row=1, column=1, padx=10, pady=2)

        def ok():
            w = wv.get().strip().replace(",", ".")
            try:
                if w and float(w) <= 0:
                    raise ValueError
                n = int(nv.get().strip() or 1)
                if n < 1:
                    raise ValueError
            except ValueError:
                messagebox.showerror(tr("Τιμές"), tr("Πλάτος: θετικός αριθμός ή κενό. Τεμάχια: ακέραιος ≥ 1."), parent=dlg)
                return
            self.file_list.item(iid, values=(w, n))
            dlg.destroy()
        ttk.Button(dlg, text="OK", command=ok).grid(row=2, column=0, columnspan=2, pady=10)
        dlg.bind("<Return>", lambda e: ok())
        dlg.grab_set()

    def pick_outdir(self):
        d = filedialog.askdirectory(title=tr("Φάκελος εξόδου"))
        if d:
            self.v["outdir"].set(d)

    def _open(self, path):
        if path and os.path.exists(path):
            try:
                os.startfile(path)
            except OSError as ex:
                messagebox.showerror(tr("Άνοιγμα"), str(ex))
        else:
            messagebox.showinfo(tr("Άνοιγμα"), tr("Δεν υπάρχει ακόμα αποτέλεσμα."))

    def open_outdir(self):
        self._open((self.last_result or {}).get("outdir"))

    def open_pdf(self):
        self._open((self.last_result or {}).get("pdf"))

    def open_manual(self):
        for cand in (os.path.join(BASE_DIR, tr("Εγχειρίδιο_DTF_Studio.html")),
                     os.path.join(os.path.dirname(sys.executable), tr("Εγχειρίδιο_DTF_Studio.html"))):
            if os.path.exists(cand):
                self._open(cand)
                return
        messagebox.showinfo(tr("Εγχειρίδιο"), tr("Δεν βρέθηκε το αρχείο Εγχειρίδιο_DTF_Studio.html."))

    def open_readme(self):
        el = os.path.join(BASE_DIR, "README.el.md")      # οι οδηγίες στα ελληνικά (README.md = αγγλικά)
        self._open(el if os.path.exists(el) else os.path.join(BASE_DIR, "README.md"))

    def show_print_order(self):
        if self.cur_machine == "dtf":
            messagebox.showinfo(tr("Σειρά εκτύπωσης - DTF ρούχα"), (
                tr("Εκτυπωτής DTF με ρολό 60 cm (Flexi).\n\n"
                "Το αρχείο έχει σε μία σελίδα το χρώμα (CMYK με halftone) και το λευκό underbase ως spot "
                "(όνομα στην καρτέλα Flexi), μικρότερο κατά το choke ώστε να μη φαίνεται στις άκρες.\n\n"
                "Στο film τυπώνεται πρώτα το χρώμα και από πάνω το λευκό: μετά τη μεταφορά το λευκό "
                "βρίσκεται από κάτω, πάνω στο ύφασμα. Τον καθρέφτη (mirror) τον ορίζει συνήθως το RIP: "
                "έλεγξέ τον στο Flexi.\n\n"
                "Φύλλο σε ρολό: όλα τα σχέδια σε ένα αρχείο πλάτους ρολού, έτοιμο για εκτύπωση και κόψιμο.")))
            return
        messagebox.showinfo(tr("Σειρά εκτύπωσης - UV Grando"), (
            tr("Grando UV 6090: κεφαλή 1 = Λευκό, κεφαλή 2 = Χρώματα + Βερνίκι.\n\n"
            "Μορφή «Μία σελίδα» (προεπιλογή): όλα σε μία σελίδα, όπως από CorelDRAW. Το Flexi τυπώνει "
            "λευκό → χρώμα → βερνίκι. Ανάγλυφο = απόχρωση του spot: βάλε στο Flexi το spot να τυπώνει N φορές.\n\n"
            "Μορφή «Πολλές σελίδες»: οι σελίδες με τη σειρά που τυπώνονται, όλες στην ίδια θέση:\n"
            "1. Σελίδες λευκού (επιπλέον λευκό / ανάγλυφο / πίσω όψη)\n"
            "2. Χρώμα (+ λευκό underbase, + βερνίκι αν είναι «ίδια σελίδα»)\n"
            "3. Σελίδες βερνικιού (σφράγισμα / ανάγλυφο βερνικιού)\n\n"
            "Τα ονόματα spot πρέπει να είναι ίδια με του Flexi (καρτέλα Flexi).")))

    def _log(self, text, tag=None):
        self.log.configure(state="normal")
        if tag is None:
            tag = "err" if "✖" in text or tr("Σφάλμα") in text else "warn" if "⚠" in text else \
                "ok" if "✔" in text else None
        self.log.insert("end", text, tag)
        self.log.see("end")
        self.log.configure(state="disabled")

    # ------------------------------------------------------------------ εντολή για τη μηχανή
    def _num(self, key, label, allow_empty=False, integer=False, signed=False):
        s = self.v[key].get().strip().replace(",", ".")
        if s == "" and allow_empty:
            return None
        try:
            val = int(float(s)) if integer else float(s)
        except ValueError:
            raise ValueError(tr('«{0}»: δεν είναι αριθμός ({1})', label, s or tr('κενό')))
        if val < 0 and not signed:
            raise ValueError(tr('«{0}»: δεν μπορεί να είναι αρνητικό', label))
        return val

    def build_argv(self, path):
        g = lambda k: self.v[k].get()
        argv = [path]
        if g("outdir").strip():
            if g("keep") == "pdf" and g("layout") != "files":
                argv += ["-o", g("outdir").strip()]          # μόνο PDF: κατευθείαν στον φάκελο, χωρίς υποφάκελο
            else:
                argv += ["-o", os.path.join(g("outdir").strip(),
                                            os.path.splitext(os.path.basename(path))[0] + "_dtf")]
        argv += ["--keep", g("keep"), "--format", g("fmt")]
        argv += ["--dpi", str(self._num("dpi", "DPI", integer=True))]
        w = self._num("width_cm", tr("Πλάτος"), allow_empty=True)
        h = self._num("height_cm", tr("Ύψος"), allow_empty=True)
        if w:
            argv += ["--width-cm", f"{w:g}"]
        elif h:
            argv += ["--height-cm", f"{h:g}"]
        if g("remove_bg"):
            argv += ["--remove-bg", g("remove_bg")]
        if g("knockout"):
            argv += ["--knockout", g("knockout")]
        dtf = g("mode_key") in ("dtf", "gang")   # DTF ρούχων: ποτέ βερνίκι / ανάγλυφο / διπλή όψη
        if g("uv") and not dtf:
            argv += ["--uv"]
        argv += ["--mode", g("mode"), "--shape", g("shape"), "--angle", f"{self._num('angle', tr('Γωνία')):g}",
                 "--dot-gain", f"{min(self._num('dot_gain', 'Dot gain'), 24):g}"]
        lpi = self._num("lpi", "LPI", allow_empty=True)
        if lpi:
            argv += ["--lpi", f"{lpi:g}"]
        md = self._num("min_dot_mm", tr("Ελάχ. κουκκίδα"), allow_empty=True)
        if md is not None:
            argv += ["--min-dot-mm", f"{md:g}"]
        argv += ["--choke-mm", f"{self._num('choke_mm', 'Choke'):g}",
                 "--border-mm", f"{self._num('border_mm', tr('Περίγραμμα')):g}",
                 "--white-passes", str(max(1, self._num("white_passes", tr("Περάσματα λευκού"), integer=True)))]
        if not g("protect_thin"):
            argv += ["--no-protect-thin"]
        if g("no_white"):
            argv += ["--no-white"]
        if g("varnish") and not dtf:
            argv += ["--varnish"]
        argv += ["--varnish-tint", f"{self._num('varnish_tint', tr('Ένταση βερνικιού')):g}"]
        if g("varnish_page") in ("same", "separate"):
            argv += ["--varnish-page", g("varnish_page")]
        name_w, name_v = g("white_name").strip(), g("varnish_name").strip()
        if not name_w or not name_v:
            raise ValueError(tr("Τα ονόματα spot (καρτέλα Flexi) δεν μπορεί να είναι κενά"))
        argv += ["--white-name", name_w, "--varnish-name", name_v, "--layout", g("layout")]
        if dtf:
            argv += ["--white-tint", str(GARMENT_TINT.get(g("garment"), 100))]
            sp = self._num("spread_mm", tr("Χρώμα έξω από το λευκό"))
            if not 0 <= sp <= 1:
                raise ValueError(tr("«Χρώμα έξω από το λευκό»: 0 έως 1 mm (συνήθως 0.1-0.2)"))
            if sp:
                argv += ["--spread-mm", f"{sp:g}"]
            argv += ["--max-cm", f"{max(1.0, self._num('roll_cm', tr('Πλάτος ρολού')) - 1):g}", "0"]
        else:
            argv += ["--max-cm", *(f"{v:g}" for v in MACHINE_MAX_CM["uv"])]
            if g("cut_contour"):
                argv += ["--cut-contour", "--cut-offset-mm", f"{self._num('cut_offset_mm', tr('Απόσταση κοπής'), signed=True):g}"]
        if dtf:                                  # DTF ρούχων: χωρίς περίγραμμα, ένα λευκό, μία σελίδα
            self._set_arg(argv, "--border-mm", "0")
            self._set_arg(argv, "--white-passes", "1")
            self._set_arg(argv, "--layout", "single")
        if g("emboss") and not dtf:
            argv += ["--emboss", g("emboss"),
                     "--emboss-levels", str(max(1, self._num("emboss_levels", tr("Περάσματα"), integer=True))),
                     "--emboss-from", g("emboss_from"), "--emboss-ink", g("emboss_ink"),
                     "--emboss-slope-mm", f"{self._num('emboss_slope_mm', tr('Πλαγιές')):g}",
                     "--emboss-cut", f"{self._num('emboss_cut', tr('Επίπεδο κάτω από')):g}",
                     "--layer-um", f"{self._num('layer_um', tr('Πάχος περάσματος')):g}"]
            eh = self._num("emboss_height_mm", tr("Μέγιστο ύψος"), allow_empty=True)
            if eh:
                argv += ["--emboss-height-mm", f"{eh:g}"]
            if g("emboss_seal"):
                argv += ["--emboss-seal"]
            if g("emboss_invert"):
                argv += ["--emboss-invert"]
            if g("depth_map").strip():
                argv += ["--depth-map", g("depth_map").strip()]
        if g("double_sided") and not dtf:
            argv += ["--double-sided"]
            if g("back_image").strip():
                argv += ["--back-image", g("back_image").strip()]
        return argv

    @staticmethod
    def _set_arg(argv, flag, value):
        if flag in argv:
            argv[argv.index(flag) + 1] = value
        else:
            argv += [flag, value]

    def copy_command(self):
        files = self.files() or [tr("εικόνα.png")]
        try:
            argv = self.build_argv(files[0])
        except ValueError as ex:
            messagebox.showerror(tr("Ρυθμίσεις"), str(ex))
            return
        cmd = "python dtf_halftone.py " + " ".join(f'"{a}"' if " " in a else a for a in argv)
        self.clipboard_clear()
        self.clipboard_append(cmd)
        self._log(tr('Αντιγράφηκε: {0}\n', cmd))

    # ------------------------------------------------------------------ εκτέλεση
    def start(self):
        if self.worker and self.worker.is_alive():
            return
        self._save_settings()
        calib = self.v["mode_key"].get() == "calib"
        files = self.files()
        if not calib and not files:
            messagebox.showinfo(tr("Εικόνες"), tr("Πρόσθεσε πρώτα μία ή περισσότερες εικόνες."))
            return
        try:
            if calib:
                jobs = [("calib", [
                    "--ink", self.v["calib_ink"].get(),
                    "--steps", str(max(1, self._num("calib_steps", tr("Βήματα"), integer=True))),
                    "--white-name", self.v["white_name"].get().strip(),
                    "--varnish-name", self.v["varnish_name"].get().strip(),
                    "--layout", "pages" if self.v["layout"].get() == "pages" else "single"]
                    + (["-o", os.path.join(self.v["outdir"].get().strip(),
                                           f"relief_test_{self.v['calib_ink'].get()}.pdf")]
                       if self.v["outdir"].get().strip() else []))]
            elif self.v["mode_key"].get() == "gang":
                rows = self.file_rows()
                base_w = self._num("width_cm", tr("Πλάτος"), allow_empty=True)
                items = []
                for p, w, n in rows:
                    if not (w or base_w):
                        raise ValueError(tr('«{0}»: δώσε πλάτος (διπλό κλικ) ή «Πλάτος εκτύπωσης»', os.path.basename(p)))
                    items.append((p, w or base_w, n))
                sheet = dict(roll_cm=self._num("roll_cm", tr("Πλάτος ρολού")), gap_mm=self._num("gap_mm", tr("Κενό")),
                             max_len_cm=self._num("max_len_cm", tr("Μέγιστο μήκος"), allow_empty=True),
                             rotate=bool(self.v["rotate"].get()))
                if sheet["roll_cm"] < 5:
                    raise ValueError(tr("Το πλάτος ρολού είναι πολύ μικρό"))
                out = None
                if self.v["outdir"].get().strip():
                    import datetime
                    out = os.path.join(self.v["outdir"].get().strip(),
                                       "gang_sheet_" + datetime.datetime.now().strftime("%Y%m%d_%H%M") + ".pdf")
                fmt = self.v["fmt"].get() if self.v["fmt"].get() in ("pdf", "ai", "both") else "pdf"
                jobs = [("gang", (self.build_argv(rows[0][0]), items, sheet, out, fmt))]
            else:
                jobs = []
                for p, w, _n in self.file_rows():
                    argv = self.build_argv(p)
                    if w:                                   # πλάτος μόνο γι' αυτό το σχέδιο
                        argv = [a for a in argv]
                        if "--width-cm" in argv:
                            argv[argv.index("--width-cm") + 1] = f"{w:g}"
                        else:
                            argv += ["--width-cm", f"{w:g}"]
                    jobs.append(("image", argv))
        except ValueError as ex:
            messagebox.showerror(tr("Ρυθμίσεις"), str(ex))
            return
        if not calib and not self._preflight_ok():
            return
        self.run_warn = 0
        self.run_btn.state(["disabled"])
        self.progress.configure(maximum=len(jobs), value=0)
        self.status.configure(text=tr("Επεξεργασία…"))
        self._log("\n" + "─" * 60 + "\n")
        self.worker = threading.Thread(target=self._work, args=(jobs,), daemon=True)
        self.worker.start()

    def _preflight_ok(self):
        """Έλεγχος πριν την εκτύπωση: ανάλυση, μέγεθος μηχανήματος, φόντο, CMYK. Ρωτάει αν βρει πρόβλημα."""
        if getattr(self, "quiet", False):
            return True
        try:
            import dtf_halftone as engine
        except Exception:
            return True
        dtf = self.cur_machine == "dtf"
        try:
            base_w = self._num("width_cm", tr("Πλάτος"), allow_empty=True)
            base_h = self._num("height_cm", tr("Ύψος"), allow_empty=True)
            dpi = self._num("dpi", "DPI", integer=True)
            mx = (max(1.0, self._num("roll_cm", tr("Πλάτος ρολού")) - 1), None) if dtf else MACHINE_MAX_CM["uv"]
        except ValueError:
            return True
        lines, warn = [], 0
        for p, w, _n in self.file_rows():
            for lvl, msg in engine.preflight(p, w or base_w, None if (w or base_w) else base_h, dpi,
                                             self.v["remove_bg"].get(), mx, need_transparent=dtf):
                warn += lvl == "warn"
                lines.append(f"{'⚠' if lvl == 'warn' else 'ℹ'} {os.path.basename(p)}: {msg}")
        if not warn:
            for ln in lines:
                self._log("  " + ln + "\n", "warn")
            return True
        return messagebox.askyesno(tr("Έλεγχος πριν την εκτύπωση"),
                                   "\n\n".join(lines) + tr("\n\nΣυνέχεια παρ' όλα αυτά;"), icon="warning")

    def _work(self, jobs):
        writer = QueueWriter(self.q)
        last = None
        errors = 0
        with contextlib.redirect_stdout(writer), contextlib.redirect_stderr(writer):
            try:
                import dtf_halftone as engine
                import relief_calibration as calib
                import gangsheet
            except Exception:
                self.q.put(("log", tr("✖ Σφάλμα φόρτωσης βιβλιοθηκών:\n") + traceback.format_exc()))
                self.q.put(("done", (None, 1)))
                return
            for i, (kind, argv) in enumerate(jobs, 1):
                try:
                    if kind == "gang":
                        base_argv, items, sheet, out, fmt = argv
                        args = engine.build_parser().parse_args(base_argv)
                        if args.format not in ("pdf", "ai", "both"):
                            print(tr("  ℹ το φύλλο βγαίνει σε PDF/AI (όχι EPS)"))
                        last = gangsheet.build(items, args, out_path=out, fmt=fmt, **sheet)
                    elif kind == "calib":
                        out = calib.run(calib.build_parser().parse_args(argv))
                        last = {"pdf": out, "outdir": os.path.dirname(out),
                                "preview": calib.preview_path(out)}
                    else:
                        last = engine.run(engine.build_parser().parse_args(argv))
                except engine.UserError as ex:
                    errors += 1
                    print(f"✖ {ex}")
                except SystemExit as ex:
                    errors += 1
                    print(tr('✖ Λάθος ρύθμιση ({0})', ex))
                except MemoryError:
                    errors += 1
                    print(tr("✖ Δεν φτάνει η μνήμη: μίκρυνε το μέγεθος εκτύπωσης ή το DPI"))
                except Exception:
                    errors += 1
                    print(tr("✖ Σφάλμα:\n") + traceback.format_exc())
                self.q.put(("progress", i))
        self.q.put(("done", (last, errors)))

    def _poll(self):
        try:
            while True:
                kind, data = self.q.get_nowait()
                if kind == "log":
                    self._log(data)
                    self.run_warn = getattr(self, "run_warn", 0) + data.count("⚠")
                elif kind == "progress":
                    self.progress.configure(value=data)
                elif kind == "ai_status":
                    ok, msg = data
                    self.ai_msg.set(msg)
                    self.ai_btn.state(["!disabled"] if ok and not self.ai_busy else ["disabled"])
                elif kind == "ai_done":
                    self.ai_busy = False
                    self.ai_btn.state(["!disabled"])
                    self.status.configure(text=tr("Έτοιμο"))
                    res, err, path = data
                    if err:
                        self.ai_msg.set("AI: " + err)
                        messagebox.showerror("AI", err)
                    else:
                        self._ai_dialog(res, path)
                elif kind == "done":
                    last, errors = data
                    self.run_btn.state(["!disabled"])
                    if last:
                        self.last_result = last
                        self._fill_preview_choices()
                    nw = getattr(self, "run_warn", 0)
                    self.status.configure(text=tr("Τελείωσε") + (tr(' με {0} σφάλμα(τα)', errors) if errors else " ✔")
                                          + (tr(' · {0} προειδοποίηση(εις) ⚠ στην καταγραφή', nw) if nw else ""))
                    if errors:
                        messagebox.showwarning(tr("Σφάλματα"), tr('{0} εικόνα(ες) δεν έγιναν. Δες την καταγραφή.', errors))
        except queue.Empty:
            pass
        self.after(100, self._poll)

    # ------------------------------------------------------------------ AI (Πρότεινε ρυθμίσεις)
    def ai_check(self):
        """Ελέγχει στο παρασκήνιο αν το AI είναι έτοιμο· το κουμπί σβήνει με εξήγηση αν όχι."""
        def work():
            try:
                import ai_suggest
                ok, msg, _names = ai_suggest.status(ai_suggest.load_config())
            except Exception as ex:  # noqa: BLE001
                ok, msg = False, f"AI: {ex}"
            self.q.put(("ai_status", (ok, msg)))
        threading.Thread(target=work, daemon=True).start()

    def _ai_image(self):
        sel = [i for i in self.file_list.selection() if i in self.paths]
        if sel:
            return self.paths[sel[0]]
        files = self.files()
        return files[0] if files else None

    def ai_suggest(self):
        if self.ai_busy:
            return
        path = self._ai_image()
        if not path:
            messagebox.showinfo("AI", tr("Πρόσθεσε μια εικόνα (και επίλεξέ την στη λίστα)."))
            return
        self.ai_busy = True
        self.ai_btn.state(["disabled"])
        self.status.configure(text=tr('Το AI σκέφτεται… ({0}, συνήθως 10-60 s, με φορτωμένη κάρτα γραφικών και λεπτά)', os.path.basename(path)))
        self.ai_msg.set(tr("AI: σκέφτεται…"))

        def work():
            try:
                import ai_suggest
                res = ai_suggest.ask_model(ai_suggest.load_config(), path)
                self.q.put(("ai_done", (res, None, path)))
            except Exception as ex:  # noqa: BLE001
                self.q.put(("ai_done", (None, str(ex), path)))
        threading.Thread(target=work, daemon=True).start()

    def _ai_dialog(self, res, path):
        import ai_suggest
        s, size = res
        try:
            width = self._num("width_cm", tr("Πλάτος"), allow_empty=True)
        except ValueError:
            width = None
        for i in self.file_list.get_children():               # πλάτος μόνο γι' αυτό το σχέδιο, αν υπάρχει
            if self.paths.get(i) == path:
                w = str(self.file_list.item(i, "values")[0]).strip().replace(",", ".")
                try:
                    width = float(w) if w else width
                except ValueError:
                    pass
        items, warns, summary = ai_suggest.build_suggestions(
            s, size, width, {k: t for k, t, _d, _p in MODES}, {k: dict(v) for k, v in CHOICES.items()})
        self.ai_msg.set(tr("AI: έτοιμο · ") + ai_suggest.load_config().get("model", ""))
        dlg = tk.Toplevel(self)
        dlg.title(tr("Προτάσεις AI · ") + os.path.basename(path))
        dlg.transient(self)
        dlg.resizable(False, False)
        body = ttk.Frame(dlg, padding=12)
        body.pack(fill="both")
        ttk.Label(body, text=summary, font=("Segoe UI", 10, "bold")).pack(anchor="w")
        ttk.Label(body, text=tr("Τσέκαρε ό,τι θέλεις να αλλάξει και πάτα «Εφαρμογή»."), foreground="#555").pack(
            anchor="w", pady=(0, 8))
        checks = []
        for field, val, label, shown, why in items:
            var = tk.BooleanVar(value=True)
            row = ttk.Frame(body)
            row.pack(fill="x", pady=2)
            ttk.Checkbutton(row, text=f"{label}: {shown}", variable=var).pack(anchor="w")
            if why:
                ttk.Label(row, text=why, foreground="#555", wraplength=440).pack(anchor="w", padx=(22, 0))
            checks.append((field, val, var))
        if warns:
            ttk.Separator(body).pack(fill="x", pady=8)
            for w in warns:
                ttk.Label(body, text="⚠ " + w, foreground="#b35c00", wraplength=460, justify="left").pack(
                    anchor="w", pady=1)
        ttk.Label(body, text=tr("Οι προτάσεις είναι βοήθεια, όχι κανόνας: κάνε δοκιμή σε μικρό κομμάτι."),
                  foreground="#888").pack(anchor="w", pady=(8, 0))
        btns = ttk.Frame(body)
        btns.pack(fill="x", pady=(10, 0))

        def apply():
            chosen = {f: v for f, v, var in checks if var.get()}
            n = len(chosen)
            if "mode" in chosen:                       # πρώτα η λειτουργία (φέρνει τις δικές της τιμές)
                self.select_mode(chosen.pop("mode"))
            target = {"halftone": "mode"}
            for f, v in chosen.items():
                self.v[target.get(f, f)].set(v)
            self._log(tr('✔ AI: εφαρμόστηκαν {0} προτάσεις για {1}\n', n, os.path.basename(path)))
            for w in warns:
                self._log("⚠ AI: " + w + "\n")
            dlg.destroy()
        ttk.Button(btns, text=tr("Εφαρμογή"), command=apply).pack(side="right")
        ttk.Button(btns, text=tr("Άκυρο"), command=dlg.destroy).pack(side="right", padx=(0, 6))
        dlg.bind("<Escape>", lambda e: dlg.destroy())
        dlg.grab_set()

    def change_language(self):
        """Η γλώσσα αλλάζει στην επόμενη εκκίνηση (τα κείμενα φτιάχνονται όταν ανοίγει η εφαρμογή)."""
        self._save_settings()
        if self.v["lang"].get() != LANG:
            messagebox.showinfo("Language / Γλώσσα",
                                "Restart DTF Studio to apply the new language.\n\n"
                                "Κλείσε και άνοιξε ξανά το DTF Studio για να αλλάξει η γλώσσα.")

    def ai_settings(self):
        import ai_suggest
        cfg = ai_suggest.load_config()
        dlg = tk.Toplevel(self)
        dlg.title(tr("Ρυθμίσεις AI"))
        dlg.transient(self)
        dlg.resizable(False, False)
        f = ttk.Frame(dlg, padding=12)
        f.pack(fill="both")
        names = {k: v[0] for k, v in ai_suggest.SOURCES.items()}
        v_src = tk.StringVar(value=names[cfg["source"]])
        v_url = tk.StringVar(value=cfg["url"] or ai_suggest.SOURCES[cfg["source"]][1])
        v_key = tk.StringVar(value=cfg["key"])
        v_model = tk.StringVar(value=cfg["model"])
        v_info = tk.StringVar(value="")
        ttk.Label(f, text=tr("Πηγή:")).grid(row=0, column=0, sticky="w", pady=3)
        src_cb = ttk.Combobox(f, textvariable=v_src, values=list(names.values()), state="readonly", width=38)
        src_cb.grid(row=0, column=1, columnspan=2, sticky="w")
        ttk.Label(f, text=tr("Διεύθυνση:")).grid(row=1, column=0, sticky="w", pady=3)
        ttk.Entry(f, textvariable=v_url, width=40).grid(row=1, column=1, columnspan=2, sticky="w")
        ttk.Label(f, text=tr("Κλειδί:")).grid(row=2, column=0, sticky="w", pady=3)
        key_e = ttk.Entry(f, textvariable=v_key, width=40, show="•")
        key_e.grid(row=2, column=1, columnspan=2, sticky="w")
        ttk.Label(f, text=tr("Μοντέλο:")).grid(row=3, column=0, sticky="w", pady=3)
        model_cb = ttk.Combobox(f, textvariable=v_model, width=30)
        model_cb.grid(row=3, column=1, sticky="w")
        ttk.Label(f, textvariable=v_info, foreground="#555", wraplength=420, justify="left").grid(
            row=4, column=0, columnspan=3, sticky="w", pady=(6, 0))
        ttk.Label(f, foreground="#888", wraplength=420, justify="left", text=(
            tr("Ollama: δωρεάν, τοπικά, χωρίς κλειδί (Εγκατάσταση_AI.bat). 9router: κλειδί και μοντέλα από το "
            "dashboard του (localhost:20128). Το μοντέλο πρέπει να «βλέπει» εικόνες."))).grid(
            row=5, column=0, columnspan=3, sticky="w", pady=(6, 0))

        def code():
            return next(k for k, n in names.items() if n == v_src.get())

        def current():
            return {"source": code(), "url": v_url.get().strip(), "key": v_key.get().strip(),
                    "model": v_model.get().strip()}

        def src_changed(_e=None):
            v_url.set(ai_suggest.SOURCES[code()][1])
            v_model.set("")
            model_cb["values"] = ()
            key_e.state(["!disabled"] if ai_suggest.SOURCES[code()][2] else ["disabled"])
            load()
        src_cb.bind("<<ComboboxSelected>>", src_changed)
        key_e.state(["!disabled"] if ai_suggest.SOURCES[cfg["source"]][2] else ["disabled"])

        def load():
            v_info.set(tr("Σύνδεση…"))
            c = current()

            def work():
                try:
                    res = ([n for n in ai_suggest.list_models(c) if n], None)
                except Exception as ex:  # noqa: BLE001
                    res = ([], str(ex))
                self.after(0, lambda: done(*res))

            def done(found, err):
                if not dlg.winfo_exists():
                    return
                model_cb["values"] = found
                if err:
                    v_info.set("✖ " + err)
                else:
                    if found and v_model.get() not in found:
                        v_model.set(found[0])
                    v_info.set(tr('✔ Συνδέθηκε: {0} μοντέλα.', len(found)))
            threading.Thread(target=work, daemon=True).start()
        ttk.Button(f, text=tr("↻ Φόρτωση"), command=load).grid(row=3, column=2, sticky="w", padx=(4, 0))

        def save():
            try:
                ai_suggest.save_config(current())
            except OSError as ex:
                messagebox.showerror("AI", tr('Δεν αποθηκεύτηκε: {0}', ex), parent=dlg)
                return
            dlg.destroy()
            self.ai_msg.set(tr("AI: έλεγχος…"))
            self.ai_check()
        b = ttk.Frame(f)
        b.grid(row=6, column=0, columnspan=3, sticky="e", pady=(10, 0))
        ttk.Button(b, text=tr("Άκυρο"), command=dlg.destroy).pack(side="right")
        ttk.Button(b, text=tr("Αποθήκευση"), command=save).pack(side="right", padx=(0, 6))
        dlg.grab_set()
        load()

    # ------------------------------------------------------------------ προεπισκόπηση
    def _fill_preview_choices(self):
        r = self.last_result or {}
        opts = []
        for key, label in [("sheet_preview", tr("Φύλλο")), ("preview_relief", tr("Ανάγλυφο")), ("preview", tr("Σε λευκό φόντο")),
                           ("preview_back", tr("Πίσω όψη")), ("check_thin", tr("Έλεγχος λεπτών γραμμών"))]:
            if r.get(key) and os.path.exists(r[key]):
                opts.append((label, r[key]))
        self.preview_opts = dict(opts)
        self.prev_choice.configure(values=[o[0] for o in opts])
        if opts:
            self.prev_choice.set(opts[0][0])
        self.show_preview()

    def show_preview(self):
        path = getattr(self, "preview_opts", {}).get(self.prev_choice.get())
        self.canvas.delete("all")
        if not path:
            self.canvas.create_text(self.canvas.winfo_width() // 2, self.canvas.winfo_height() // 2,
                                    text=tr("Η προεπισκόπηση εμφανίζεται εδώ\nμετά τη δημιουργία"), fill="#666",
                                    justify="center")
            return
        try:
            from PIL import Image, ImageTk
            img = Image.open(path)
            cw, ch = max(self.canvas.winfo_width(), 50), max(self.canvas.winfo_height(), 50)
            img.thumbnail((cw - 10, ch - 10))
            self.preview_img = ImageTk.PhotoImage(img)
            self.canvas.create_image(cw // 2, ch // 2, image=self.preview_img)
        except Exception as ex:
            self.canvas.create_text(10, 10, anchor="nw", text=tr('Δεν φορτώνει: {0}', ex))

    def on_close(self):
        if self.worker and self.worker.is_alive():
            if not messagebox.askyesno(tr("Έξοδος"), tr("Η επεξεργασία τρέχει ακόμα. Έξοδος;")):
                return
        self._save_settings()
        self.destroy()


def selftest(outdir, files):
    """DTF_Studio.exe --selftest <φάκελος> <εικόνα>: τρέχει κάθε λειτουργία χωρίς χρήστη και γράφει
    selftest.json (χρήσιμο για να ελεγχθεί ότι το .exe έχει όλες τις βιβλιοθήκες)."""
    app = App(files)
    app.no_save = True
    app.quiet = True
    app.machine_store = {}
    app.withdraw()
    app.v["outdir"].set(outdir)
    modes = [m[0] for m in MODES]
    report, state = [], {"i": -1}

    def step():
        # περιμένει και το «done» από την ουρά (το κουμπί ξαναενεργοποιείται μόνο τότε)
        if (app.worker and app.worker.is_alive()) or app.run_btn.instate(["disabled"]):
            app.after(200, step)
            return
        if state["i"] >= 0:
            report.append({"mode": modes[state["i"]], "status": app.status.cget("text"),
                           "pdf": (app.last_result or {}).get("pdf")})
        state["i"] += 1
        if state["i"] >= len(modes):
            log = app.log.get("1.0", "end")
            with open(os.path.join(outdir, "selftest.json"), "w", encoding="utf-8") as f:
                json.dump({"report": report, "log": log}, f, ensure_ascii=False, indent=1)
            app.destroy()
            return
        app.select_mode(modes[state["i"]])
        app.start()
        app.after(300, step)

    app.after(300, step)
    app.mainloop()


def main():
    if len(sys.argv) > 2 and sys.argv[1] == "--selftest":
        os.makedirs(sys.argv[2], exist_ok=True)
        selftest(sys.argv[2], [a for a in sys.argv[3:] if os.path.isfile(a)])
        return
    files = [a for a in sys.argv[1:] if os.path.isfile(a)]
    App(files).mainloop()


if __name__ == "__main__":
    main()
