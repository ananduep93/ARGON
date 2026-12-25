# An old installed copy is running in the tray. The new installer is started the way the app starts it.
# Afterwards there must be exactly one copy, the new one, with the settings and models still there.
param([string]$Old, [string]$New, [string]$NewVersion)
$ErrorActionPreference = "Stop"
$name = "ARGON"
$exe = "$env:LOCALAPPDATA\Programs\$name\$name.exe"
$data = "$env:LOCALAPPDATA\$name"

function Copies { @(Get-Process $name -ErrorAction SilentlyContinue) }
function Wait-For([scriptblock]$Check, [string]$What) {
    foreach ($i in 1..120) { if (& $Check) { return }; Start-Sleep -Milliseconds 500 }
    throw "never happened: $What"
}

# "Start-Process -Wait" also waits for everything the program starts, and an update starts the app, which stays open.
function Run([string]$Program, [string]$Options) {
    $process = Start-Process $Program $Options -PassThru
    if (-not $process.WaitForExit(180000)) { throw "$Program is still busy after 3 minutes" }
}

Run $Old "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART"
New-Item -ItemType Directory -Force "$data\speech\ml-test" | Out-Null
'{"set_up": true, "voice_language": "ml", "sites": {"My site": "https://example.com"}}' | Set-Content "$data\settings.json"
"model" | Set-Content "$data\speech\ml-test\model.onnx"

Start-Process $exe "--tray"
Wait-For { (Copies).Count -eq 1 } "the old copy starts"
$oldId = (Copies)[0].Id
Start-Sleep 5
Run $exe "--tray"          # a second start must close itself
if ((Copies).Count -ne 1) { throw "two copies of the old version run" }

Run $New "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /UPDATE=1"
Wait-For { (Copies).Count -ge 1 -and (Copies)[0].Id -ne $oldId } "the new copy starts"
Start-Sleep 6
$now = Copies
if ($now.Count -ne 1) { throw "$($now.Count) copies run after the update" }
if ($now[0].Id -eq $oldId) { throw "the old copy still runs" }
$version = (Get-Item $exe).VersionInfo.ProductVersion
if ($version -ne $NewVersion) { throw "version is $version, not $NewVersion" }
$settings = Get-Content "$data\settings.json" | ConvertFrom-Json
if ($settings.voice_language -ne "ml" -or $settings.sites."My site" -ne "https://example.com") { throw "settings were lost" }
if (-not (Test-Path "$data\speech\ml-test\model.onnx")) { throw "models were lost" }
if (Test-Path "$data\errors.log") { if ((Get-Item "$data\errors.log").Length) { Get-Content "$data\errors.log"; throw "the app wrote errors" } }
"OK: one copy runs, version $version, settings and models kept"

Run "$env:LOCALAPPDATA\Programs\$name\unins000.exe" "/VERYSILENT /SUPPRESSMSGBOXES"
Wait-For { -not (Test-Path $exe) } "it uninstalls"
if (Copies) { throw "a copy runs after uninstalling" }
"OK: uninstalls while running"
