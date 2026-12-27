@echo off
cd /d "%~dp0"
py -m pip install PyQt5 nepali-datetime pyinstaller || exit /b 1
py -m PyInstaller --noconfirm --windowed --name NepaliCalendar --icon calendar_icon.ico --add-data "calendar_icon.png;." --collect-data nepali_datetime NepaliCalendar.py || exit /b 1
set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" (echo Install Inno Setup 6, then run this again. & exit /b 1)
"%ISCC%" windows_setup.iss
