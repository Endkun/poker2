@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ========================================
echo          ONLINE POKER
echo ========================================
where python >nul 2>nul
if errorlevel 1 (
  echo Pythonが見つかりません。Pythonをインストールしてください。
  pause
  exit /b 1
)
python -m pip install -r requirements.txt
if errorlevel 1 (
  echo ライブラリのインストールに失敗しました。
  pause
  exit /b 1
)
start "Online Poker HTTP" cmd /k "python -m http.server 8000 --directory client"
python server\main.py
pause
