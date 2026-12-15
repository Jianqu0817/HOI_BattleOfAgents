[CmdletBinding()]
param([string]$VisualStudioDir = '', [string]$OutputDirectory = '', [switch]$Training, [switch]$Telemetry, [switch]$RegionCoverage, [switch]$Reinforcement)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
if ([int]($Training.IsPresent) + [int]($Telemetry.IsPresent) + [int]($RegionCoverage.IsPresent) + [int]($Reinforcement.IsPresent) -gt 1) { throw 'Choose one standalone air module per build' }
$name = if ($Training) { 'iron_air_training_v1.dll' } elseif ($Telemetry) { 'iron_air_telemetry_v1.dll' } elseif ($RegionCoverage) { 'iron_air_region_coverage_v1.dll' } elseif ($Reinforcement) { 'iron_air_reinforcement_v1.dll' } else { 'iron_air_navy_v2.dll' }
if (!$OutputDirectory) {
    $folder = if ($Training) { 'runs/native-air-training-v1' } elseif ($Telemetry) { 'runs/native-air-telemetry-v1' } elseif ($RegionCoverage) { 'runs/native-air-region-coverage-v1' } elseif ($Reinforcement) { 'runs/native-air-reinforcement-v1' } else { 'runs/native-air-navy-v2' }
    $OutputDirectory = Join-Path $root $folder
}
$out = [IO.Path]::GetFullPath($OutputDirectory)
New-Item -ItemType Directory -Force -Path $out | Out-Null
# Reuse an imported x64 toolchain instead of repeatedly growing its environment.
$reuseToolchain = !$VisualStudioDir -and $env:VSCMD_ARG_TGT_ARCH -eq 'x64' -and $env:VCToolsInstallDir -and (Get-Command cl.exe -ErrorAction SilentlyContinue)
if (!$reuseToolchain) {
    if (!$VisualStudioDir) {
        $vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio/Installer/vswhere.exe'
        $VisualStudioDir = & $vswhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
    }
    if (!$VisualStudioDir) { throw 'Visual Studio C++ tools required' }
    $vcvars = Join-Path $VisualStudioDir 'VC/Auxiliary/Build/vcvars64.bat'
    foreach ($line in (& $env:ComSpec /d /c ('call "' + $vcvars + '" >nul 2>&1 && set'))) {
        if ($line -match '^([^=]+)=(.*)$') { [Environment]::SetEnvironmentVariable($matches[1], $matches[2], 'Process') }
    }
    if ($LASTEXITCODE) { throw 'vcvars64 failed' }
}
Push-Location $out
try {
    $dll = Join-Path $out $name
    $defines = @(if ($Training) { '/DIRON_AIR_TRAINING' } elseif ($Telemetry) { '/DIRON_AIR_TELEMETRY' } elseif ($RegionCoverage) { '/DIRON_AIR_REGION_COVERAGE' } elseif ($Reinforcement) { '/DIRON_AIR_REINFORCEMENT' })
    if (Test-Path $dll) { [IO.File]::Open($dll, 'Open', 'ReadWrite', 'None').Dispose() }
    & cl.exe /nologo /O2 /MT /W4 /WX /utf-8 /EHsc /std:c++20 /LD @defines (Join-Path $PSScriptRoot 'command_air_navy.cpp') /link bcrypt.lib "/OUT:$name"
    if ($LASTEXITCODE) { throw 'Air/navy sidecar compile failed' }
    Write-Output "Built $dll"
} finally { Pop-Location }
