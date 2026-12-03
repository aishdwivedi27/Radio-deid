# Stop De-identification Station (desktop shortcut). Always stop the app before shutting down the computer.
$App = Split-Path -Parent $MyInvocation.MyCommand.Path
$Station = Split-Path -Parent $App
$env:DEID_SETTINGS = Join-Path $Station 'settings.toml'
Set-Location $App
& (Join-Path $Station 'venv\Scripts\python.exe') -m app stop
if ($LASTEXITCODE -ne 0) { Read-Host 'The app did not stop. Press Enter to close this window' }
exit $LASTEXITCODE
