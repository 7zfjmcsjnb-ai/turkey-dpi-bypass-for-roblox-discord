@echo off
chcp 65001 >nul
net session >nul 2>&1
if not errorlevel 1 goto admin
echo Yonetici izni isteniyor...
if "%~1"=="" goto elevate
powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -ArgumentList '%*' -Verb RunAs"
exit /b
:elevate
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
    echo Python 3.8+ bulunamadi ^(Microsoft Store kisayolu degil, gercek Python kurulu olmali^).
    echo https://www.python.org/downloads/ adresinden "Add python.exe to PATH" secenegiyle kur.
    pause
    exit /b 1
)
echo Tam mod basliyor. Bu pencere acik kaldigi surece calisir.
echo Kapatinca DNS ve proxy ayarlari otomatik geri alinir.
%PY% bypass.py --full --profile vodafone %*
pause
