@echo off
rem Copytrader fuer Windows: Doppelklick richtet beim ersten Mal ein und startet danach.
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  echo Python fehlt. Bitte den "Windows installer (64-bit)" von python.org installieren.
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" py -3 -m venv .venv
if errorlevel 1 goto fehler
".venv\Scripts\python.exe" -m pip install -q --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto fehler
".venv\Scripts\python.exe" copytrader.py ready
if not errorlevel 1 goto start
".venv\Scripts\python.exe" copytrader.py setup
if errorlevel 1 goto fehler
echo.
echo In MT5 den EA JimBeamCopier auf einen Chart ziehen und Algo-Trading einschalten, dann weiter.
pause
:start
".venv\Scripts\python.exe" copytrader.py start
:fehler
echo.
echo Beendet. Neu einrichten: config.json loeschen und diese Datei erneut starten.
pause
