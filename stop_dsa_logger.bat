@echo off
setlocal

set "BASE_DIR=%~dp0"
if "%BASE_DIR:~-1%"=="\" set "BASE_DIR=%BASE_DIR:~0,-1%"
set "TARGET=%BASE_DIR%\app\server.py"

powershell -NoProfile -Command ^
  "$target = [regex]::Escape($env:TARGET);" ^
  "$procs = Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -and $_.CommandLine -match $target };" ^
  "if (-not $procs) { Write-Host 'DSA Logger server is not running.'; exit 0 }" ^
  "foreach ($p in $procs) { Write-Host ('Stopping DSA Logger server (PID: ' + $p.ProcessId + ')...'); Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue }" ^
  "Write-Host 'DSA Logger server stopped.'"

endlocal
