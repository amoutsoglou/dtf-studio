@echo off
REM UV DTF αυτοκόλλητο με ΑΝΑΓΛΥΦΟ βερνίκι για Flexi: σύρε εικόνα εδώ.
REM BORDER = λευκό περίγραμμα σε mm (3-5 = κλασικό αυτοκόλλητο, 0 = χωρίς)
REM WHITE_PASSES = περάσματα λευκού (σε μία σελίδα ρυθμίζεται στο Flexi· με --layout pages μπαίνουν σε σελίδες πριν το χρώμα)
set BORDER=3
set WHITE_PASSES=1
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
python -c "import numpy, PIL, cv2, scipy" 2>nul
if errorlevel 1 python -m pip install pillow numpy opencv-python scipy
if "%~1"=="" (
    echo Συρε μια εικονα πανω σε αυτο το αρχειο.
    pause
    exit /b 0
)
for %%F in (%*) do (
    python "%~dp0dtf_halftone.py" "%%~F" --uv --remove-bg auto --width-cm 8 --border-mm %BORDER% --white-passes %WHITE_PASSES% --emboss passes --emboss-levels 6 --emboss-ink white --emboss-seal --white-name White --varnish-name RDG_GLOSS
)
pause
