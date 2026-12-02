# DTF Studio

[Ελληνικά](README.el.md)

Prepress tool for a small print shop with two machines, both driven by **SAi Flexi**:

- **DTF garment printer** (60 cm roll): halftone for soft fades, white underbase with choke,
  colour spread, white strength by garment colour, gang sheets with shape-based nesting.
- **UV flatbed** (Grando 6090: head 1 = white, head 2 = CMYK + varnish): UV DTF stickers with white
  border and CutContour cut line, varnish/white relief in passes, double-sided prints for glass/acrylic,
  height calibration chart.

Output: PDF / AI / EPS with **Separation spot colours** (White, RDG_GLOSS, CutContour), overprint and
layers, ready for Flexi's "Use Printer Spot Colors". Optional AI assistant via a local
[Ollama](https://ollama.com) model or [9router](https://www.npmjs.com/package/9router).

The interface is available in **English** (default) and **Greek**: Settings → Language / Γλώσσα (restart to apply),
or set the environment variable `DTF_LANG=el`.

## Installation
1. Python 3.9+ from python.org (tick "Add to PATH").
2. `pip install pillow numpy opencv-python scipy`

Run the windowed app with `python dtf_studio.py`, or build a single-file Windows exe with
`build_exe.bat` (output in `dist\`, ~110 MB, starts in a few seconds).

## Browser version: `dtf_studio.html`
Double-click `dtf_studio.html`: opens in Chrome/Edge, no Python, no installation. Same modes as the app
(sticker, relief, photo, double-sided, DTF garment, calibration) and the same PDF for Flexi. Drop images
in, press "Create PDF", and only the PDF is downloaded. Everything is processed inside the browser;
nothing is uploaded. It has no "one PDF per pass" layout (single page or multiple pages only).

## The DTF Studio app
1. On the left choose the job: UV DTF sticker / Sticker with relief / Photo with relief (on the table) /
   Double-sided / DTF garment / Height calibration. Settings are filled in automatically.
2. "Add…" one or more images and, optionally, an output folder.
3. Adjust anything in the tabs (ⓘ = explanation on hover).
4. "▶ Create PDF". The right side shows previews (on white, relief, back side, thin-line check);
   the log below lists warnings (low resolution, thin lines, etc.).

- Settings (e.g. spot names in the Flexi tab) are saved in `%APPDATA%\DTF_Studio\settings.json`.
- Help → "Copy command" gives the same job as a command line.

### Two machines, fully separate
Top left (or the "Machine" menu) selects **👕 DTF garments** (60 cm roll) or **🖨 UV Grando 6090**.
Each machine shows only its own modes and tabs and remembers its own settings (spot names, LPI, choke,
output folder, file format). The app opens on the last machine used.
- DTF garments: "DTF garment (halftone)" and "DTF gang sheet on roll". No varnish, relief, double-sided or border.
- UV Grando: sticker, sticker with relief, photo with relief, double-sided, calibration.
- Rarely used settings (angle, dot resolution, PDF layout, relief slopes, …): Settings → "Advanced settings".

### Newer options
- **Garment colour** (DTF, Basic tab): dark → white 100%, light → 70%, white → 50%. Less white ink and a
  softer hand on light garments (`--white-tint`).
- **Colour outside the white** (DTF, White tab): spread of 0.1–0.2 mm. Colour extends slightly past solid
  edges while the white stays put, so a small misregistration shows no white line (`--spread-mm`).
- **Cut line** (UV, Basic tab): vector path in spot colour "CutContour" on its own layer, for a plotter /
  Flexi Cut. "Cut offset" −0.3 = slightly inside the edge (`--cut-contour --cut-offset-mm`). Shown in
  magenta in the preview.
- **Pre-print check** (both machines): before processing, checks the resolution at final size (< 150 DPI),
  whether the artwork fits the machine (DTF roll / 60×90 table), CMYK files and, for DTF, images without
  a transparent background. If something is found it asks "Continue?". At the end the status bar shows how
  many warnings are in the log.

## Command line
- Drag an image onto `DTF_halftone.bat`, or:
- `python dtf_halftone.py image.png --remove-bg auto --width-cm 28`

**What is kept (`--keep`, "Save" in the app):**
- `pdf` (default): **only the PDF**, next to the image (or in the output folder).
- `previews`: PDF + preview images in a `<name>_dtf` folder.
- `all`: everything, including white/varnish/pass masks as PNG (for other RIPs).

Anything not kept goes to the Windows temp folder (the app shows its previews from there).

With `--keep all` the `<name>_dtf` folder contains:

| File | What it is |
|---|---|
| `_print.png` | Final image for the RIP: 300 DPI, alpha only 0% or 100% |
| `_white_underbase.png` | White layer with choke (black = white ink) |
| `_varnish.png` | (only `--uv`) varnish/gloss mask |
| **`_flexi.pdf`** | **For Flexi: Color + White (spot, overprint) + Varnish (spot, overprint, tint %)** |
| `_preview_black / _white / _transparent.png` | How it will look on a black or white garment |

## Recipes
**ChatGPT image with a fake white background, T-shirt:**
`python dtf_halftone.py art.png --remove-bg white --width-cm 28 --lpi 35`

**Black T-shirt, the black of the design becomes the fabric (softer hand, less ink):**
`python dtf_halftone.py art.png --remove-bg auto --knockout black --width-cm 28`

**UV DTF sticker with a 3 mm white border and double white:**
`python dtf_halftone.py sticker.png --uv --remove-bg auto --width-cm 8 --border-mm 3 --white-passes 2`

UV DTF order (xTool/Atomm): white → colour → varnish on the adhesive side of the A film, then laminate
with the B film. xTool advises **no** relief on sticker film (it may crack or lift); test with
`UV_DTF_relief.bat`.

**Vintage/distressed texture with dithering instead of dots:** `--mode fs` (Floyd–Steinberg) or `--mode bayer`.

## Main settings
| Setting | Default | Note |
|---|---|---|
| `--lpi` | 35 (UV: 55) | Lower = bigger, more visible dots. DTF garments 25–45 |
| `--angle` | 22.5 | Screen angle (22.5 / 45 are classic) |
| `--shape` | round | round, square, diamond (dots), line, cross, wave, crosswave |
| `--wave-amp / --wave-len` | 0.35 / 4 | wave/crosswave only: amplitude and wavelength in cells |
| `--min-dot-mm` | 0.25 (UV: 0.2) | Smaller dots are removed (powder won't hold / they peel) |
| `--choke-mm` | 0.15 | How much the white shrinks so no white halo shows |
| `--no-protect-thin` | – | By default lines/letters thinner than ~2×choke keep their white (1 px inside the edge, or all of it below ~0.25 mm), otherwise they would print transparent. This turns that off |
| `--thin-mm` | 0.5 1.0 | Limits of the thin-line check (red / orange) |
| `--border-mm` | 0 (sticker .bat files: 3) | White sticker border. The whole shape gets white and varnish. 3–5 mm = classic sticker |
| `--white-passes` | 1 | White underbase passes. 2–3 for more opaque white on dark/clear surfaces; extra passes go on pages before the colour |
| `--knockout` | – | black / white: the fabric colour becomes transparent |
| `--ko-start / --ko-end` | 0.08 / 0.35 | How aggressive the knockout is |
| `--c2a-opaque` | 0.85 | If dark areas of the design get eaten, lower it (e.g. 0.75) |
| `--solid-above / --clear-below` | 0.92 / 0.06 | Above this stays solid, below this is removed |

## PDF layout: single page (default), pages or files
**Single page (`--layout single`)**, like a CorelDRAW PDF that printed correctly on the Grando: one page
with layers **Color** + **white** (spot) + **RDG_GLOSS** (spot, overprint). Flexi prints white → colour → varnish.
- Relief on a single page: the height is stored as the **tint** of the spot (white or varnish):
  100% = N passes, 1/N = one pass. In Flexi set that spot to print N times.
- White passes > 1: on a single page you set them in Flexi.
- Check with the calibration PDF (also single page, tint k/N) that the squares step up. If not, Flexi does
  not turn tint into height → use "multiple pages".

**Multiple pages (`--layout pages`)**: one page per pass, all in the same position.

**Separate files (`--layout files`)**: one PDF per pass, numbered in print order
(`_01_White_pass_1.pdf` … `_NN_Color.pdf` … `_RDG_GLOSS.pdf`). In Flexi 21+: Production Manager →
select all in order → right-click "Create layer job" (SAi's official multi-layer workflow).

### Flexi checklist (from SAi's guide and the Signs101 forum)
- "RIP & Print": **untick "Ignore overprint"**, otherwise white/varnish may knock out the colour.
- Tick **"Use Printer Spot Colors"** and map the spot names to White / Varnish.
- Colour mode with white/varnish (e.g. CMYKWV).
- Spot names without spaces: a single space is enough for nothing to print, with no error.
  The app has ready pairs: RDG_WHITE/RDG_GLOSS (Roland), White/RDG_GLOSS, Spot1/Spot2, White/Varnish.

### Maximum relief height
`--emboss-height-mm 0.5`: passes are computed as height ÷ "pass thickness". Typical: 10–20 layers,
~0.1–1 mm. Above ~1.5 mm the script warns (cracking / head strike).
**Double-sided output is always on pages** (back and front colour cannot share a page).

## PDF for Flexi
The PDF has 3 layers (also visible in Acrobat/Illustrator):
1. **Color**: the image with transparency
2. **White**: spot colour with overprint, so it does not knock out the colour below
3. **Varnish**: spot colour with overprint, tint `--varnish-tint` (e.g. 50 = semi-gloss)

| Setting | Default | |
|---|---|---|
| `--white-name` | White | Name Flexi expects for white |
| `--varnish-name` | RDG_GLOSS | Name for varnish |
| `--varnish-tint` | 100 | Varnish tint % |
| `--varnish` | – | Add varnish without `--uv` |
| `--no-white` | – | No white |
| `--white-dots` | shrink | White under halftone dots: shrink / full / none |
| `--no-pdf` | – | Do not write a PDF |
| `--varnish-page` | separate with `--emboss`, else same | `same` = varnish on the colour page, `separate` = on its own page after (when colour and varnish share a head) |

A plain viewer (Edge/Chrome) or the Flexi/CorelDRAW screen shows white (light blue) and varnish ON TOP of
the colour because it does not simulate overprint. That is display only; a CorelDRAW PDF looks the same.
For a correct preview use Acrobat → Output Preview / Overprint Preview, or Flexi itself.

**Important:** spot names must match EXACTLY (including case) the names configured in Flexi for the
white/varnish channels.

## Double-sided (glass, acrylic, shop windows)
Drag one image onto `UV_double_sided.bat` (same on both sides) or two images (1st front, 2nd back).
`python dtf_halftone.py front.png --back-image back.png --double-sided --uv --remove-bg auto --width-cm 8 --border-mm 3 --white-passes 2`

Page order:
1. **Color back (mirrored)**: seen through the clear material
2. **White blocker** × `--white-passes`: a white wall between the two sides
3. **Color**: the front
4. **Varnish**: on its own page (colour and varnish share a head on the Grando)

Only meaningful on clear objects. Cannot be combined with relief.

## Varnish relief (3D texture)
`python dtf_halftone.py logo.png --uv --width-cm 8 --emboss passes --emboss-levels 6`

- **passes** (recommended, used by `UV_DTF_relief.bat`): page 1 = Color + White without varnish,
  pages 2..N+1 = one varnish pass each (page 2 = whole design/base … last = peaks only).
  Print ALL pages in order, in the same position. Only this gives real height.
- **tint**: a single varnish channel with tint proportional to height (20% low → 100% high).
- **both**: page 1 with tint AND pass pages. **Don't print them all** (double varnish).

**Photo on a flat surface (wood, plexi, aluminium, tile):** drag it onto `UV_photo_relief.bat`
(no background removal, 20 cm wide, 8 passes, height from `detail`).

**Default in both relief .bat files: height from WHITE ink (cheaper than varnish).**
The Grando has 2 heads: head 1 prints white, head 2 colour AND varnish. Because colour and varnish come from
the same head, varnish goes on its own page so the colour cures first:
1. Pages 1…N: white passes (the 1st is the whole design = underbase, then smaller and smaller)
2. Page N+1: Colour
3. Last page: varnish everywhere (seal)

### More relief settings
(ideas from Mimaki 2.5D Texture Maker, Roland VersaWorks, eufyMake Studio)

| Setting | Default | What it does |
|---|---|---|
| `--emboss-from` | bright | Height source: `bright` light = high, `dark` dark = high, `detail` texture/brush strokes/hair (best for photos), `edges` outlines only |
| `--emboss-detail-mm` | 1.5 | For `detail`: small = fine texture, large = volumes |
| `--emboss-ink` | varnish | `varnish` = clear relief over the colour. `white` = relief from white UNDER the colour. `passes` only |
| `--emboss-seal` | – | Varnish everywhere for a smooth gloss finish, on its own last page |
| `--emboss-slope-mm` | 0 | Each higher pass shrinks this much → smooth slopes instead of steps (e.g. 0.05–0.15) |
| `--emboss-cut` | 0 | % of height below which it stays flat → less ink (e.g. 10–20) |
| `--layer-um` | 20 | Thickness of one pass in µm, for the height estimate. Measure it on your printer |

### Height calibration (once per printer / Flexi setting)
1. Double-click `Relief_calibration.bat`. It writes to `calibration\`:
   `relief_test_varnish_10steps.pdf` and `relief_test_white_10steps.pdf` (+ `_preview.png`).
2. Print each one (all pages, same position, the print mode you will use).
3. Measure the `10x` square and the substrate next to it with a caliper:
   **µm per pass = (height of 10x − substrate) / 10**
4. Put the number in `--layer-um`.

Your own depth map (e.g. from eufyMake Studio or an AI model): `--depth-map depth.png`.
Inverted result: `--emboss-invert`.

## Lettering and thin-line check
Each run writes `_check_thin.png` and reports the % of the design that is:
- **red**: solid lines under 0.5 mm (risky, may not print/may break)
- **orange**: 0.5–1 mm (borderline). Above 1 mm is safe

DTF lettering guidance (Kolormatrix): bold typefaces, letters ≥ 4–5 mm (11–14 pt), script ≥ 6.4 mm (18 pt),
line weight ≥ 1 mm. Check at real size, not zoomed in.

## Dot quality, dot gain, FM, Illustrator, EPS
- **Dot gain (`--dot-gain 10`)**: dots spread on film/UV and fades darken. With 10–15% dots are thinned
  before screening (50% → ~40%). Find the value with a test print.
- **Dot resolution (`--dpi 600` or `720`)**: rounder, cleaner dots. Large sizes are reduced automatically
  (~35 MP limit) to save memory.
- **Stochastic FM (`--mode fm`)**: blue-noise dots with no pattern and no moiré, for photos.
- **Illustrator (`--format ai` or `both`)**: PDF-compatible `.ai` with the same content.
- **EPS (`--format eps` or `pdf+eps`)**: PostScript 3 for RIPs that want EPS (AcroRIP, Maintop, …), spots as
  Separation with overprint. Multi-page jobs become numbered files. Verified with Ghostscript.

## DTF gang sheet on a roll
In the app: "DTF gang sheet on roll". Add all designs of the order and **double-click** each row to set
width (cm) and copies. Sheet tab: roll width (60 cm), gap (5 mm), maximum length, 90° rotation.
Each design is screened like "DTF garment" and placed by its SHAPE (not its bounding box) to save film.
One PDF (or AI) with Color + white spot in overprint; each design is embedded once and repeated, so the file
stays small. Command line:
`python gangsheet.py logo.png:28:2 logo.png:9:6 --roll-cm 60 --gap-mm 5`

## AI: "Suggest settings" and assistant
The **"✨ Suggest settings"** button looks at the selected image and suggests mode, background removal,
knockout, halftone and (for relief) the height source, each with an explanation; nothing changes without
**"Apply"**. The **AI assistant** tab answers questions about settings, Flexi and printing, optionally with
the selected image. Both use the same AI source (Settings → AI settings…):

| Source | Address | Key | Note |
|---|---|---|---|
| Ollama (local) | `http://127.0.0.1:11434/v1` | no | free, offline; set up with `Εγκατάσταση_AI.bat` (AI installer) |
| 9router | `http://localhost:20128/v1` | from its dashboard | `npm install -g 9router`, then `9router`; models from many providers |
| Other OpenAI-compatible | e.g. `https://openrouter.ai/api/v1` | yes | OpenRouter, LM Studio, OpenAI… |

The model must accept images. The setting is stored in `%APPDATA%\DTF_Studio\ai.json`.
With 9router the question/image goes to the provider you configured; with Ollama it stays on your PC.

### Ollama models by PC
| PC | Model | Download | Note |
|---|---|---|---|
| No GPU, 8 GB RAM | `qwen3-vl:2b` | 1.9 GB | light, ~30–90 s per image on CPU |
| 4–6 GB GPU or 16 GB RAM | `qwen3-vl:4b` (or `gemma3:4b`) | 3.3 GB | good balance for laptops |
| 8 GB GPU (RTX 2070, 3060 8GB) | **`qwen3-vl:8b`** | 6.2 GB | recommended |
| 12–16 GB GPU | `gemma3:12b` | 8.2 GB | stronger |
| 24 GB GPU | `qwen3-vl:32b` | 21 GB | best |

`Εγκατάσταση_AI.bat` (AI installer) detects GPU/RAM/disk, installs Ollama via winget if missing, downloads a
suitable model and writes the setting. Dry run: `Εγκατάσταση_AI.bat -DryRun`.

## Notes
- If your RIP (Maintop, CADlink, AcroRIP, …) builds the white itself, give it only `_print.png` and set the choke there.
- Always test on a small piece of film first: the smallest dot that holds depends on film, powder and pressure.

## License
MIT, see [LICENSE](LICENSE).
