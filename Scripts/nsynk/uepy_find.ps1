# Prints the path of the Unreal Engine's bundled python.exe for the project this plugin sits in (used by uepy.cmd).
$proj = $env:MONO_PROJECT
if (-not $proj) {
    foreach ($start in @($PSScriptRoot, (Get-Location).Path)) {
        $d = $start
        while ($d) {
            if (Get-ChildItem -Path $d -Filter *.uproject -File -ErrorAction SilentlyContinue) { $proj = $d; break }
            $d = Split-Path $d -Parent
        }
        if ($proj) { break }
    }
}
if (-not $proj) { exit 2 }
$assoc = (Get-Content (Get-ChildItem $proj -Filter *.uproject | Select-Object -First 1).FullName -Raw | ConvertFrom-Json).EngineAssociation
$root = $null
$dat = Join-Path $env:ProgramData "Epic\UnrealEngineLauncher\LauncherInstalled.dat"
if (Test-Path $dat) {
    $root = ((Get-Content $dat -Raw | ConvertFrom-Json).InstallationList | Where-Object { $_.AppName -eq "UE_$assoc" } | Select-Object -First 1).InstallLocation
}
if (-not $root) {
    try { $root = (Get-ItemProperty "HKCU:\Software\Epic Games\Unreal Engine\Builds" -ErrorAction Stop).$assoc } catch {}
}
if (-not $root) { $root = "C:\Program Files\Epic Games\UE_$assoc" }
$py = Join-Path $root "Engine\Binaries\ThirdParty\Python3\Win64\python.exe"
if (Test-Path $py) { $py } else { exit 2 }
