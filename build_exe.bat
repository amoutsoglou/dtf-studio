@echo off
REM Φτιάχνει το DTF_Studio.exe (μία φορά, ή όταν αλλάξει ο κώδικας). Το exe μπαίνει στον φάκελο "dist".
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
cd /d "%~dp0"
python -m pip install --upgrade pyinstaller pillow numpy opencv-python scipy
set MANUAL=
if exist "Εγχειρίδιο_DTF_Studio.html" set MANUAL=--add-data "Εγχειρίδιο_DTF_Studio.html;."
python -m PyInstaller --noconfirm --clean --onefile --windowed --name DTF_Studio ^
  --icon dtf_studio.ico --add-data "dtf_studio.ico;." --add-data "README.md;." --add-data "README.el.md;." %MANUAL% ^
  --hidden-import dtf_halftone --hidden-import relief_calibration --hidden-import flexi_pdf --hidden-import gangsheet --hidden-import ai_suggest --hidden-import ai_assistant --hidden-import i18n --hidden-import lang_en ^
  --exclude-module matplotlib --exclude-module pandas --exclude-module IPython --exclude-module torch --exclude-module torchvision --exclude-module torchaudio --exclude-module tensorflow ^
  dtf_studio.py
echo.
if exist "dist\DTF_Studio.exe" (echo ✔ Έτοιμο: dist\DTF_Studio.exe) else (echo ✖ Κάτι πήγε στραβά - δες τα μηνύματα παραπάνω)
pause
