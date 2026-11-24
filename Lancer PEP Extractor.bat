@echo off
rem Double-cliquez sur ce fichier pour demarrer PEP Extractor sous Windows (prise en charge experimentale, sans OCR).
cd /d "%~dp0"
set "PY="
py -3.12 -c "" >nul 2>&1 && set "PY=py -3.12"
if not defined PY py -3.11 -c "" >nul 2>&1 && set "PY=py -3.11"
if not defined PY (
  echo Python 3.11 ou 3.12 est introuvable. Installez-le depuis https://www.python.org/downloads/ puis relancez.
  pause
  exit /b 1
)
%PY% lancer.py
if errorlevel 1 pause
