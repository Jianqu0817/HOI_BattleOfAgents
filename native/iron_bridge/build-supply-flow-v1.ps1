[CmdletBinding()]
param([string]$VisualStudioDir = '', [string]$OutputDirectory = '',
      [switch]$HubQuery, [switch]$ProvinceAvailability)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
if ($HubQuery -and $ProvinceAvailability) { throw 'Choose one native supply module per build' }
$module = if ($ProvinceAvailability) { 'supply_availability_v1' } elseif ($HubQuery) { 'supply_hub_v1' } else { 'supply_flow_v1' }
if (!$OutputDirectory) { $OutputDirectory = Join-Path $root ('runs/native-' + $module.Replace('_', '-')) }
$mode = if ($ProvinceAvailability) { '2' } elseif ($HubQuery) { '1' } else { '0' }
$modeDefine = '/DIRON_SUPPLY_MODE=' + $mode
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
    $dll = Join-Path $out "iron_$module.dll"
    if (Test-Path $dll) { throw "Refusing to overwrite existing DLL: $dll" }
    & cl.exe /nologo /O2 /MT /W4 /WX /utf-8 /EHsc /std:c++20 /LD $modeDefine (Join-Path $PSScriptRoot 'supply_flow_v1_sidecar.cpp') /link bcrypt.lib "/OUT:iron_$module.dll"
    if ($LASTEXITCODE) { throw 'Supply flow sidecar compile failed' }
    & cl.exe /nologo /O2 /MT /W4 /WX /utf-8 /EHsc /std:c++20 (Join-Path $PSScriptRoot 'supply_flow_v1_test_host.cpp') /link bcrypt.lib /OUT:supply_flow_v1_test_host.exe
    if ($LASTEXITCODE) { throw 'Supply flow fakehost compile failed' }
    & ./supply_flow_v1_test_host.exe
    if ($LASTEXITCODE) { throw 'Supply flow fakehost failed' }
    Write-Output "Built $dll"
} finally { Pop-Location }
