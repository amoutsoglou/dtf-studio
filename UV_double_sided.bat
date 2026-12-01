@echo off
REM ΔΙΠΛΗΣ ΟΨΗΣ αυτοκόλλητο UV DTF / εκτύπωση στην πίσω πλευρά διάφανου (γυαλί, ακρυλικό, βιτρίνα).
REM Σύρε ΜΙΑ εικόνα = ίδια και στις δύο όψεις.
REM Σύρε ΔΥΟ εικόνες = η 1η μπροστά, η 2η πίσω (αν βγουν ανάποδα, μετονόμασέ τες π.χ. 1_front, 2_back).
REM Σειρά σελίδων PDF: χρώμα πίσω (καθρέφτης) -> λευκό -> χρώμα μπροστά -> βερνίκι.
REM WIDTH = πλάτος cm, BORDER = λευκό περίγραμμα mm (0 = χωρίς), WHITE_PASSES = λευκά ανάμεσα (2 = πιο αδιαφανές)
set WIDTH=8
set BORDER=3
set WHITE_PASSES=2
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
python -c "import numpy, PIL, cv2, scipy" 2>nul
if errorlevel 1 (
    echo Εγκατασταση βιβλιοθηκων Python, περιμενε λιγο...
    python -m pip install pillow numpy opencv-python scipy
)
if "%~1"=="" (
    echo Συρε μια ή δυο εικονες πανω σε αυτο το αρχειο.
    pause
    exit /b 0
)
set BACK=
if not "%~2"=="" set BACK=--back-image "%~2"
python "%~dp0dtf_halftone.py" "%~1" %BACK% --double-sided --uv --remove-bg auto --width-cm %WIDTH% --border-mm %BORDER% --white-passes %WHITE_PASSES% --white-name White --varnish-name RDG_GLOSS
pause
