@echo off
cd /d "%~dp0"
title Local AI

where python >nul 2>nul
if errorlevel 1 (
  echo Python is not installed. Installing it now...
  winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
  echo.
  echo Python installed. Close this window and double-click this file again.
  pause & exit /b
)

where ollama >nul 2>nul
if errorlevel 1 (
  echo Ollama is not installed. Installing it now...
  winget install -e --id Ollama.Ollama --accept-package-agreements --accept-source-agreements
  echo.
  echo Ollama installed. Close this window and double-click this file again.
  pause & exit /b
)

echo Installing Python packages (first run only takes a minute)...
python -m pip install --quiet --disable-pip-version-check -r requirements.txt

echo Making sure the AI model is downloaded (first time is about 2.5 GB)...
for /f "usebackq delims=" %%m in (`python -c "import json;print(json.load(open('config.json'))['model'])"`) do set MODEL=%%m
ollama pull %MODEL%

echo Starting the chat window...
python app.py
pause
