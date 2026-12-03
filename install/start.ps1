# Start De-identification Station (desktop shortcut). Runs the app in the background and opens the browser.
# The app folder is where this file is; the private Python and settings.toml are one level up (SPEC 15.2).
$App = Split-Path -Parent $MyInvocation.MyCommand.Path
$Station = Split-Path -Parent $App
$env:DEID_SETTINGS = Join-Path $Station 'settings.toml'
Set-Location $App
& (Join-Path $Station 'venv\Scripts\python.exe') -m app start
if ($LASTEXITCODE -ne 0) { Read-Host 'The app did not start. Press Enter to close this window' }
exit $LASTEXITCODE
