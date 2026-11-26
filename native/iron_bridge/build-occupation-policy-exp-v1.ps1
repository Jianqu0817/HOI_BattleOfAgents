[CmdletBinding()]
param([string]$VisualStudioDir = '', [string]$OutputDirectory = '', [switch]$GarrisonPriority, [switch]$StatePolicy, [switch]$GarrisonTemplate, [switch]$ReleaseCountry, [switch]$AutonomyPromotion, [switch]$ReleaseOptions, [switch]$PlayerManagement, [switch]$AutonomyTransitions)
$ErrorActionPreference = 'Stop'
if ($AutonomyTransitions -and (!$PlayerManagement -or !$ReleaseOptions)) { throw '-AutonomyTransitions requires -PlayerManagement -ReleaseOptions' }
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$variants = @('v1', 'v2', 'v3', 'v4', 'v5', 'v6', 'v7')
$level = if ($ReleaseOptions) {6} elseif ($PlayerManagement -and $GarrisonTemplate) {3} elseif ($PlayerManagement -and $StatePolicy) {2} elseif ($PlayerManagement) {1} elseif ($AutonomyPromotion) {5} elseif ($ReleaseCountry) {4} elseif ($GarrisonTemplate) {3} elseif ($StatePolicy) {2} elseif ($GarrisonPriority) {1} else {0}
$variant = $variants[$level]
if (!$OutputDirectory) { $OutputDirectory = Join-Path $root $(if ($PlayerManagement) {'runs/native-occupation-v1'} else {"runs/native-occupation-policy-exp-$variant"}) }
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
    $name = if ($PlayerManagement) {'iron_occupation_v1.dll'} else {"iron_occupation_policy_exp_$variant.dll"}
    $dll = Join-Path $out $name
    if (Test-Path $dll) { throw "Refusing to overwrite existing DLL: $dll" }
    [string[]]$defines = @()
    $options = @('GARRISON_PRIORITY', 'STATE_POLICY', 'GARRISON_TEMPLATE', 'RELEASE_COUNTRY', 'AUTONOMY_PROMOTION', 'RELEASE_OPTIONS')
    for ($i = 0; $i -lt $level; ++$i) { $defines += "/DIRON_$($options[$i])" }
    if ($PlayerManagement) { $defines += '/DIRON_OCCUPATION_MANAGEMENT' }
    if ($AutonomyTransitions) { $defines += '/DIRON_AUTONOMY_TRANSITIONS' }
    & cl.exe /nologo /O2 /MT /W4 /WX /utf-8 /EHsc /std:c++20 /LD @defines (Join-Path $PSScriptRoot "occupation_policy_experimental.cpp") /link bcrypt.lib "/OUT:$name"
    if ($LASTEXITCODE) { throw "Occupation policy sidecar compile failed" }
    Write-Output "Built $dll"
} finally { Pop-Location }
