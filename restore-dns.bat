@echo off
chcp 65001 >nul
net session >nul 2>&1
if errorlevel 1 (
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)
cd /d "%~dp0"
set "PY="
python -c "import sys" >nul 2>&1 && set "PY=python"
if not defined PY (
    py -3 -c "import sys" >nul 2>&1 && set "PY=py -3"
)
if not defined PY (
    echo Python bulunamadi; PowerShell ile dogrudan tum fiziksel bagdastirici DNS'leri Otomatik yapiliyor...
    powershell -NoProfile -Command "Get-NetAdapter | Where-Object { $_.Status -eq 'Up' -and -not $_.Virtual } | ForEach-Object { Set-DnsClientServerAddress -InterfaceIndex $_.ifIndex -ResetServerAddresses }; ipconfig /flushdns"
    schtasks /delete /tn BypassDnsGuard /f >nul 2>&1
    powershell -NoProfile -Command "Get-ChildItem Cert:\LocalMachine\Root | Where-Object { $_.Subject -eq 'CN=BypassLocalTLS12' } | Remove-Item"
    pause
    exit /b 0
)
%PY% bypass.py --restore
echo.
echo Internet yine acilmiyorsa: Ayarlar ^> Ag ve Internet ^> Ag bagdastiricisi ^> DNS'i "Otomatik" yap.
pause
