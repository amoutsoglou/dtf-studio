@echo off
REM Φτιάχνει PDF δοκιμής ύψους ανάγλυφου (βερνίκι ΚΑΙ λευκό) στον φάκελο "calibration".
REM Τύπωσε τα, μέτρα το ψηλότερο τετράγωνο και βάλε το αποτέλεσμα στο --layer-um.
REM Άλλαξε STEPS για περισσότερα/λιγότερα βήματα.
set STEPS=10
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
python -c "import numpy, PIL, cv2, scipy" 2>nul
if errorlevel 1 (
    echo Εγκατασταση βιβλιοθηκων Python, περιμενε λιγο...
    python -m pip install pillow numpy opencv-python scipy
)
python "%~dp0relief_calibration.py" --ink varnish --steps %STEPS% --white-name White --varnish-name RDG_GLOSS
python "%~dp0relief_calibration.py" --ink white --steps %STEPS% --white-name White --varnish-name RDG_GLOSS
pause
