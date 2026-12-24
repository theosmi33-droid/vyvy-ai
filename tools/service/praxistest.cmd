@echo off
rem Praxistest unter Windows mit Docker Desktop: Doppelklick richtet beim ersten Mal ein, startet Vyvy und oeffnet die Seite.
rem praxistest.cmd auswerten schreibt praxistest-auswertung.md, praxistest.cmd beenden haelt Vyvy an.
chcp 65001 > nul
cd /d "%~dp0"
set C=docker compose -f compose.yaml -f compose.praxistest.yaml
docker info > nul 2>&1
if errorlevel 1 (
  echo Docker Desktop läuft nicht. Bitte Docker Desktop starten, warten bis es bereit ist, und noch einmal versuchen.
  pause
  exit /b 1
)
if "%~1"=="auswerten" goto auswerten
if "%~1"=="beenden" goto beenden
docker image inspect vyvy-dienst > nul 2>&1
if errorlevel 1 (
  echo Erste Einrichtung: Das Programm wird gebaut und das Modell geladen, 7,5 GB. Bitte den Rechner eingeschaltet lassen.
  %C% build
  if errorlevel 1 goto fehler
)
%C% run --rm einrichten
if errorlevel 1 goto fehler
%C% up -d
if errorlevel 1 goto fehler
curl -fsS -o nul --retry 60 --retry-delay 1 --retry-all-errors http://127.0.0.1:8000/health
if errorlevel 1 goto fehler
start "" http://127.0.0.1:8000/
exit /b 0
:auswerten
%C% run --rm auswerten > praxistest-auswertung.md
if errorlevel 1 goto fehler
echo Gespeichert: %~dp0praxistest-auswertung.md
pause
exit /b 0
:beenden
%C% down
exit /b 0
:fehler
%C% logs pruefen
echo Vyvy konnte nicht starten. Der Grund steht in den Zeilen darüber.
pause
exit /b 1
