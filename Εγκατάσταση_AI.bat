@echo off
REM Εγκατάσταση AI για το DTF Studio: Ollama + μοντέλο εικόνας ανάλογα με τον υπολογιστή.
REM Διπλό κλικ. Για δοκιμή χωρίς εγκατάσταση: Εγκατάσταση_AI.bat -DryRun
chcp 65001 >nul
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install_ai.ps1" %*
echo.
pause
