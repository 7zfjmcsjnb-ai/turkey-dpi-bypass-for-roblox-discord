@echo off
chcp 65001 >nul
net session >nul 2>&1
if not errorlevel 1 goto admin
echo Yonetici izni isteniyor...
powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
exit /b
:admin
cd /d "%~dp0"
set "PY="
python -c "import sys" >nul 2>&1 && set "PY=python"
if not defined PY (
    py -3 -c "import sys" >nul 2>&1 && set "PY=py -3"
)
if not defined PY (
    echo Python 3.8+ bulunamadi. https://www.python.org/downloads/ adresinden "Add python.exe to PATH" secenegiyle kur.
    pause
    exit /b 1
)
%PY% gui.py --launch
if errorlevel 1 pause
