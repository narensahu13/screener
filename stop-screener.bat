@echo off
setlocal EnableExtensions
cd /d "%~dp0"

echo Stopping NSE Screener on ports 8000 and 5173 ...
powershell -NoProfile -Command ^
  "foreach ($port in 8000,5173) {" ^
  "  $conns = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue;" ^
  "  foreach ($c in $conns) { Write-Host ('Stopping PID {0} on port {1}' -f $c.OwningProcess, $port); Stop-Process -Id $c.OwningProcess -Force -ErrorAction SilentlyContinue }" ^
  "}"
echo Done.
endlocal
