[CmdletBinding()]
param([string]$VisualStudioDir = '', [string]$OutputDirectory = '', [switch]$StateDemand, [switch]$StateForfeit, [switch]$PlayerRounds, [switch]$PuppetDemand, [switch]$LiberateDemand, [switch]$GovernmentDemand, [switch]$NavyDemand)
$ErrorActionPreference = 'Stop'
if (($PuppetDemand -or $LiberateDemand -or $GovernmentDemand -or $NavyDemand) -and !$PlayerRounds) { throw 'Typed demands require -PlayerRounds' }
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$variant = if ($StateForfeit) {'v3'} elseif ($StateDemand) {'v2'} else {'v1'}
if (!$OutputDirectory) { $OutputDirectory = Join-Path $root $(if ($PlayerRounds) {'runs/native-peace-conference-v1'} else {"runs/native-peace-conference-exp-$variant"}) }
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
    $name = if ($PlayerRounds) {'iron_peace_conference_v1.dll'} else {"iron_peace_conference_exp_$variant.dll"}
    $dll = Join-Path $out $name
    if (Test-Path $dll) { throw "Refusing to overwrite existing DLL: $dll" }
    [string[]]$defines = @()
    if ($StateDemand -or $StateForfeit -or $PlayerRounds) { $defines += '/DIRON_PEACE_STATE_DEMAND' }
    if ($StateForfeit -or $PlayerRounds) { $defines += '/DIRON_PEACE_STATE_FORFEIT' }
    if ($PlayerRounds) { $defines += '/DIRON_PEACE_PLAYER_ROUNDS' }
    if ($PuppetDemand) { $defines += '/DIRON_PEACE_PUPPET_DEMAND' }
    if ($LiberateDemand) { $defines += '/DIRON_PEACE_LIBERATE_DEMAND' }
    if ($GovernmentDemand) { $defines += '/DIRON_PEACE_GOVERNMENT_DEMAND' }
    if ($NavyDemand) { $defines += '/DIRON_PEACE_NAVY_DEMAND' }
    & cl.exe /nologo /O2 /MT /W4 /WX /utf-8 /EHsc /std:c++20 /LD @defines (Join-Path $PSScriptRoot 'peace_conference_experimental.cpp') /link bcrypt.lib "/OUT:$name"
    if ($LASTEXITCODE) { throw 'Peace conference sidecar compile failed' }
    Write-Output "Built $dll"
} finally { Pop-Location }
