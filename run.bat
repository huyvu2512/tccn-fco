@echo off
cd /d "%~dp0"
python main.py
if %errorlevel% neq 0 (
    echo.
    echo Co loi xay ra khi chay tool!
    pause
)
