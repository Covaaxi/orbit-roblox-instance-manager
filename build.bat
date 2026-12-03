@echo off
cd /d "%~dp0"
python -m pip install -q -r requirements.txt pyinstaller
python -m PyInstaller --noconfirm --clean Orbit.spec
echo.
echo Built dist\Orbit.exe
