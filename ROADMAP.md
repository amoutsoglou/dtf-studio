# DTF Studio – roadmap

## Done
- **AI "Suggest settings" + "Apply" button** (`ai_suggest.py`, 24 Nov 2026): uses an OpenAI-compatible API,
  so it works with Ollama, 9router or any other provider. The selected image (downscaled to ~1024 px) is
  sent to a vision model, which answers in JSON with a mode, background removal, knockout, halftone type,
  relief height source and warnings. Each suggestion has an explanation and nothing changes without "Apply".
  Numeric checks (resolution, thin lines) are done by the app's own code, not by the model; the JSON is
  strictly validated so only known values reach the settings.
- **AI assistant tab** using the same AI source (Ollama / 9router / OpenAI-compatible).
- **Two machines fully separated** (DTF garments / UV Grando), each with its own modes, tabs and settings.
- **Garment colour → white strength, colour spread, CutContour cut line, pre-print check.**

## Ideas for later
- ~~English user interface~~ done (Settings → Language).
- Gang sheet order from text (AI): "2 logos back 28 cm, 6 chest 9 cm" → gang sheet rows.
- TIFF CMYK + White for RIPs that want TIFF.
- Dedicated models (not Ollama): background removal (BiRefNet), upscaling (Real-ESRGAN), depth map (Depth-Anything).
- Gang sheet and the newer options in the HTML version too.
