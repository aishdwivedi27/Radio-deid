# De-identification Station installer for Windows 10/11 (SPEC 15.3, INSTALL_GUIDE A10, F5).
#
#   .\install.ps1              first install (run from C:\DeidStation\app\install)
#   .\install.ps1 -Update      update (run from C:\DeidStation\app-new\install): stop, swap app -> app-old and
#                              app-new -> app, reinstall the private Python from the new wheelhouse, migrate, doctor
#   .\install.ps1 -Uninstall   remove the app, app-old and the private Python; the data folder and
#                              settings.toml are never deleted
#
# Offline: packages come only from wheelhouse\win_amd64 (--no-index --require-hashes). Nothing here sends
# data anywhere. Non-interactive use (tests): -DataRoot <folder> -Port <n> -ServiceUser <name> -Yes -NoShortcuts
param(
    [switch]$Update,
    [switch]$Uninstall,
    [string]$DataRoot = '',
    [int]$Port = 0,
    [string]$ServiceUser = '',
    [switch]$Yes,
    [switch]$NoShortcuts
)
$ErrorActionPreference = 'Stop'

$App = Split-Path -Parent $PSScriptRoot
$Station = Split-Path -Parent $App
$Current = Join-Path $Station 'app'
$SettingsFile = Join-Path $Station 'settings.toml'
$Venv = Join-Path $Station 'venv'
$VenvPy = Join-Path $Venv 'Scripts\python.exe'
$Folders = @('inbox', 'output', 'app_data', 'backups', 'logs')
$CloudMarkers = @('onedrive', 'icloud', 'dropbox', 'google drive', 'googledrive', 'box sync', 'cloudstorage')
$ShortcutNames = @('Start De-identification Station', 'Stop De-identification Station')

function Say([string]$Message) { Write-Host $Message }
function Fail([string]$Message) {
    Write-Host "ERROR: $Message" -ForegroundColor Red
    exit 1
}
function Ask([string]$Question, [string]$Default) {
    if ($Yes) { return $Default }
    $answer = Read-Host "$Question [$Default]"
    if ([string]::IsNullOrWhiteSpace($answer)) { return $Default }
    return $answer.Trim()
}
function Confirm-Word([string]$Question, [string]$Word) {
    if ($Yes) { return }
    $answer = Read-Host "$Question Type $Word to continue"
    if ($answer -cne $Word) { Fail 'Stopped: not confirmed. Nothing was changed.' }
}

function Test-WindowsVersion {
    $v = [Environment]::OSVersion.Version
    if ($v.Major -lt 10 -or $v.Build -lt 19045) {
        Fail "Windows 10 22H2 or Windows 11 is required (this is $v). See guide A1."
    }
    Say "Windows $v : OK"
}

function Find-Python {
    foreach ($candidate in @(@('py', '-3.12'), @('python'))) {
        try {
            $exe = $candidate[0]
            $rest = @($candidate | Select-Object -Skip 1)
            $out = & $exe @rest -c 'import sys; print(sys.version_info[:2] == (3, 12)); print(sys.executable)'
            if ($LASTEXITCODE -eq 0 -and $out[0] -eq 'True') {
                Say "Python 3.12: $($out[1])"
                return $out[1]
            }
        } catch { continue }
    }
    Fail 'Python 3.12 not found. Install it (guide A6, tick "Add python.exe to PATH") and run this again.'
}

function Read-Setting([string]$Key) {
    if (-not (Test-Path $SettingsFile)) { return '' }
    $line = Select-String -Path $SettingsFile -Pattern "^\s*$Key\s*=\s*(.+?)\s*(#.*)?$" | Select-Object -First 1
    if ($null -eq $line) { return '' }
    return $line.Matches[0].Groups[1].Value.Trim('"').Replace('/', '\')
}

function Test-DataRoot([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path -PathType Container)) {
        Fail "The data folder $Path does not exist. Create it first (guide A7) and run this again."
    }
    $lower = $Path.ToLower()
    foreach ($marker in $CloudMarkers) {
        if ($lower.Contains($marker)) { Fail "The data folder $Path is inside a cloud-synced folder ($marker). Choose another folder." }
    }
    foreach ($root in @($env:OneDrive, $env:OneDriveCommercial, $env:OneDriveConsumer)) {
        if ($root -and $lower.StartsWith($root.ToLower())) { Fail "The data folder $Path is inside OneDrive. Choose another folder." }
    }
    $probe = Join-Path $Path '.deid_write_test'
    try {
        Set-Content -LiteralPath $probe -Value 'x' -Encoding ascii
        Remove-Item -LiteralPath $probe -Force
    } catch { Fail "The data folder $Path is not writable." }
    Say "Data folder $Path : exists, writable, not cloud-synced (encryption is checked by the doctor)"
}

function Initialize-DataRoot([string]$Path, [string]$User) {
    foreach ($name in $Folders) { New-Item -ItemType Directory -Force -Path (Join-Path $Path $name) | Out-Null }
    $appData = Join-Path $Path 'app_data'
    # Only the user that runs the app, Administrators and SYSTEM (SIDs, so this works in any Windows language).
    & icacls $appData /inheritance:r /grant:r "${User}:(OI)(CI)F" '*S-1-5-32-544:(OI)(CI)F' '*S-1-5-18:(OI)(CI)F' | Out-Null
    if ($LASTEXITCODE -ne 0) { Fail "Could not restrict $appData to $User (icacls). Is the user name right?" }
    Say "Created $($Folders -join ', ') in $Path; app_data restricted to $User, Administrators, SYSTEM"
}

function Install-Venv([string]$Python, [string]$From) {
    $wheels = Join-Path $From 'wheelhouse\win_amd64'
    if (-not (Test-Path $wheels)) { throw "wheelhouse\win_amd64 is missing from the release" }
    if (Test-Path $Venv) { Remove-Item -Recurse -Force $Venv }
    & $Python -m venv $Venv
    if ($LASTEXITCODE -ne 0) { throw 'could not create the private Python environment' }
    Say 'Installing packages from the wheelhouse (offline, hash-checked); this takes a few minutes...'
    & $VenvPy -m pip install --quiet --disable-pip-version-check --no-index --find-links $wheels `
        --require-hashes -r (Join-Path $From 'requirements.lock')
    if ($LASTEXITCODE -ne 0) { throw 'package install failed' }
    Say "Private Python environment ready: $Venv"
}

function Write-Settings([string]$Root, [int]$PortNumber) {
    $r = $Root.TrimEnd('\').Replace('\', '/')
    $ref = (Join-Path $Current 'reference').Replace('\', '/')
    $text = @"
# Written by install.ps1 (SPEC 15.2). Nothing secret goes in this file.
data_root = "$r"
port = $PortNumber
input_roots = ["$r/inbox", "$ref"]  # PACS exports, and the synthetic sample for the install test (guide C7)
"@
    if (Test-Path $SettingsFile) { Copy-Item $SettingsFile "$SettingsFile.bak" -Force }
    [IO.File]::WriteAllText($SettingsFile, $text.Replace("`r`n", "`n") + "`n", (New-Object Text.UTF8Encoding $false))
    Say "Settings written: $SettingsFile"
}

function Get-Desktops {
    $list = @()
    foreach ($kind in @('CommonDesktopDirectory', 'DesktopDirectory')) {
        $d = [Environment]::GetFolderPath($kind)
        if ($d) { $list += $d }
    }
    return $list
}

function New-Shortcuts {
    $shell = New-Object -ComObject WScript.Shell
    $scripts = @('start.ps1', 'stop.ps1')
    foreach ($desktop in Get-Desktops) {
        try {
            for ($i = 0; $i -lt 2; $i++) {
                $lnk = $shell.CreateShortcut((Join-Path $desktop "$($ShortcutNames[$i]).lnk"))
                $lnk.TargetPath = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
                $lnk.Arguments = "-NoProfile -ExecutionPolicy Bypass -File `"$(Join-Path $Current $scripts[$i])`""
                $lnk.WorkingDirectory = $Current
                $lnk.Save()
            }
            Say "Shortcuts created on $desktop"
            return
        } catch { continue }
    }
    Say 'WARNING: could not create desktop shortcuts; start the app with start.ps1 in the app folder.'
}

function Remove-Shortcuts {
    foreach ($desktop in Get-Desktops) {
        foreach ($name in $ShortcutNames) {
            $p = Join-Path $desktop "$name.lnk"
            if (Test-Path $p) { Remove-Item -Force $p -ErrorAction SilentlyContinue }
        }
    }
}

function Invoke-App([string]$Folder, [string[]]$Arguments) {
    $env:DEID_SETTINGS = $SettingsFile
    Push-Location $Folder
    try {
        & $VenvPy -m app @Arguments | Out-Host
        return $LASTEXITCODE
    } finally { Pop-Location }
}

function Stop-Station([string]$Folder) {
    if (-not (Test-Path $VenvPy) -or -not (Test-Path $SettingsFile)) { return }
    $code = Invoke-App $Folder @('stop')
    if ($code -ne 0) { Fail 'The app could not be stopped. Stop it (or restart the computer) and run this again.' }
}

function Invoke-Doctor {
    Say ''
    Say 'Doctor check (every line should say PASS; see guide A11):'
    $code = Invoke-App $Current @('doctor')
    if ($code -ne 0) { Write-Host 'Doctor found a FAIL: stop and contact the consultant.' -ForegroundColor Red }
    return $code
}

function Install-Fresh {
    Test-WindowsVersion
    $python = Find-Python
    if ($App -ne $Current) { Fail "Unzip the release into $Current (guide A9). For an update use -Update." }
    $defaultRoot = Read-Setting 'data_root'
    if (-not $defaultRoot) { $defaultRoot = $(if (Test-Path 'D:\') { 'D:\DeidData' } else { 'C:\DeidData' }) }
    $root = if ($DataRoot) { $DataRoot } else { Ask 'Data folder' $defaultRoot }
    $defaultPort = Read-Setting 'port'
    if (-not $defaultPort) { $defaultPort = '8765' }
    $portText = if ($Port -gt 0) { "$Port" } else { Ask 'Port' $defaultPort }
    $portNumber = 0
    if (-not [int]::TryParse($portText, [ref]$portNumber) -or $portNumber -lt 1024 -or $portNumber -gt 65535) {
        Fail "Port must be a number from 1024 to 65535 (got $portText)."
    }
    $user = if ($ServiceUser) { $ServiceUser } else { Ask 'Windows user that will run the app' $env:USERNAME }
    $resolved = Resolve-Path -LiteralPath $root -ErrorAction SilentlyContinue
    if ($resolved) { $root = $resolved.Path }
    Test-DataRoot $root
    Stop-Station $Current
    Initialize-DataRoot $root $user
    try { Install-Venv $python $Current } catch { Fail "$_" }
    Write-Settings $root $portNumber
    if (-not $NoShortcuts) { New-Shortcuts }
    exit (Invoke-Doctor)
}

function Undo-Swap([string]$OldVenv) {
    if (Test-Path $Venv) { Remove-Item -Recurse -Force $Venv -ErrorAction SilentlyContinue }
    if (Test-Path $OldVenv) { Rename-Item $OldVenv 'venv' }
    Rename-Item $Current 'app-new'
    Rename-Item (Join-Path $Station 'app-old') 'app'
}

function Install-Update {
    Test-WindowsVersion
    $python = Find-Python
    if ($App -eq $Current) { Fail "Unzip the new release into $(Join-Path $Station 'app-new') and run its installer (guide F4, F5)." }
    if (-not (Test-Path $Current) -or -not (Test-Path $SettingsFile)) { Fail "No installed station found in $Station." }
    Stop-Station $Current
    Confirm-Word 'Make the station backup first (guide F2).' 'YES'
    Set-Location $Station
    [Environment]::CurrentDirectory = $Station
    $old = Join-Path $Station 'app-old'
    if (Test-Path $old) { Remove-Item -Recurse -Force $old }
    Rename-Item $Current 'app-old'
    try { Rename-Item $App 'app' } catch { Rename-Item $old 'app'; Fail "Could not rename $App to app: $_" }
    $oldVenv = Join-Path $Station 'venv-old'
    if (Test-Path $oldVenv) { Remove-Item -Recurse -Force $oldVenv }
    if (Test-Path $Venv) { Rename-Item $Venv 'venv-old' }
    try {
        Install-Venv $python $Current
        if ((Invoke-App $Current @('migrate')) -ne 0) { throw 'database migration failed' }
    } catch {
        Undo-Swap $oldVenv
        Fail "Update failed ($_). The previous version is back in place; the database copy taken before migrating is in app_data\pre_upgrade_<time>."
    }
    if (Test-Path $oldVenv) { Remove-Item -Recurse -Force $oldVenv }
    Say "Updated. The previous version is kept in $old for rollback."
    exit (Invoke-Doctor)
}

function Uninstall-Station {
    if ($App -ne $Current) { Fail "Run the uninstaller from $Current\install." }
    $root = Read-Setting 'data_root'
    Confirm-Word "This removes the app, app-old and the private Python from $Station. The data folder ($root) and settings.toml are kept." 'UNINSTALL'
    Stop-Station $Current
    Remove-Shortcuts
    Set-Location $Station
    [Environment]::CurrentDirectory = $Station
    foreach ($name in @('venv', 'venv-old', 'app-old', 'app')) {
        $p = Join-Path $Station $name
        if (Test-Path $p) { Remove-Item -Recurse -Force $p }
    }
    Say "Uninstalled. Kept: $SettingsFile and the data folder $root (never deleted by the uninstaller)."
    exit 0
}

if ($Update -and $Uninstall) { Fail 'Choose -Update or -Uninstall, not both.' }
if ($Uninstall) { Uninstall-Station }
elseif ($Update) { Install-Update }
else { Install-Fresh }
