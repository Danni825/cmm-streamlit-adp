@echo off
setlocal
cd /d "%~dp0"
if not exist ".streamlit" mkdir ".streamlit"
if not exist ".streamlit\secrets.toml" (
  copy "secrets.toml.example" ".streamlit\secrets.toml" >nul
  echo Fill ADP_APP_KEY in the file, save it, close Notepad, then run this launcher again.
  notepad ".streamlit\secrets.toml"
  exit /b
)
if not exist ".venv\Scripts\python.exe" (
  python -m venv .venv
  if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m streamlit run streamlit_app.py
exit /b
:failed
echo Setup failed. Check that Python is installed and the network is available.
pause
