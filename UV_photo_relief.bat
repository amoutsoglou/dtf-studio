@echo off
REM ΦΩΤΟΓΡΑΦΙΑ με ΑΝΑΓΛΥΦΟ βερνίκι για Flexi (επίπεδη επιφάνεια: ξύλο, plexi, αλουμίνιο, πλακάκι...).
REM Σύρε φωτογραφία(ες) εδώ. Βγάζει PDF μίας σελίδας: Color + λευκό ανάγλυφο (απόχρωση = ύψος) + βερνίκι.
REM Άλλαξε εδώ: WIDTH = πλάτος σε cm, LEVELS = περάσματα (περισσότερα = πιο ψηλό ανάγλυφο),
REM SOURCE = detail (υφή/λεπτομέρειες, για φωτογραφίες) | bright | dark | edges (περιγράμματα)
REM INK = white (φθηνό λευκό ανάγλυφο κάτω από το χρώμα, προτείνεται) | varnish (διάφανο πάνω από το χρώμα)
REM EXTRA = π.χ. --emboss-seal (γυαλιστερό φινίρισμα), --emboss-slope-mm 0.1, --no-white
set WIDTH=20
set LEVELS=8
set SOURCE=detail
set INK=white
set EXTRA=--emboss-seal
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
python -c "import numpy, PIL, cv2, scipy" 2>nul
if errorlevel 1 (
    echo Εγκατασταση βιβλιοθηκων Python, περιμενε λιγο...
    python -m pip install pillow numpy opencv-python scipy
)
if "%~1"=="" (
    echo Συρε μια φωτογραφια πανω σε αυτο το αρχειο.
    pause
    exit /b 0
)
for %%F in (%*) do (
    python "%~dp0dtf_halftone.py" "%%~F" --width-cm %WIDTH% --emboss passes --emboss-levels %LEVELS% --emboss-from %SOURCE% --emboss-ink %INK% --white-name White --varnish-name RDG_GLOSS %EXTRA%
)
pause
