@echo off
REM Σύρε μια ή περισσότερες εικόνες πάνω σε αυτό το αρχείο.
REM Άλλαξε τις ρυθμίσεις στη γραμμή python παρακάτω (π.χ. --width-cm 28 --knockout black).
chcp 65001 >nul
set PYTHONIOENCODING=utf-8

REM --- Έλεγχος / εγκατάσταση βιβλιοθηκών (μόνο την πρώτη φορά) ---
python -c "import numpy, PIL, cv2, scipy" 2>nul
if errorlevel 1 (
    echo Εγκατασταση βιβλιοθηκων Python, περιμενε λιγο...
    python -m pip install --upgrade pip
    python -m pip install pillow numpy opencv-python scipy
    if errorlevel 1 (
        echo.
        echo Η εγκατασταση απετυχε. Ελεγξε οτι εχεις internet και οτι η Python ειναι στο PATH.
        pause
        exit /b 1
    )
)

if "%~1"=="" (
    echo Συρε μια εικονα πανω σε αυτο το αρχειο.
    pause
    exit /b 0
)

for %%F in (%*) do (
    python "%~dp0dtf_halftone.py" "%%~F" --remove-bg auto --width-cm 28 --lpi 35
)
pause
