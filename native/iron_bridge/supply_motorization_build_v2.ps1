[CmdletBinding()]
param([string]$VisualStudioDir = '', [string]$OutputDirectory = '', [switch]$AlliedAccess,
      [switch]$TransportPriority, [switch]$EquipmentPriority, [switch]$LandEquipmentPriority)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
if (([int]$AlliedAccess.IsPresent+[int]$TransportPriority.IsPresent+[int]$EquipmentPriority.IsPresent+[int]$LandEquipmentPriority.IsPresent) -gt 1) { throw 'Choose one supply settings module per build' }
$variant = if ($LandEquipmentPriority) { 'land_equipment_priorities_v1' } elseif ($EquipmentPriority) {'country_equipment_priorities_v1'} elseif ($TransportPriority) { 'supply_transport_priority_v1' } elseif ($AlliedAccess) { 'supply_allies_v1' } else { 'supply_motorization_v2' }
if (!$OutputDirectory) { $OutputDirectory = Join-Path $root ('runs/native-'+$variant.Replace('_','-')) }
[string[]]$options = if ($LandEquipmentPriority) { '/DIRON_LAND_EQUIPMENT_PRIORITY' } elseif ($EquipmentPriority) {'/DIRON_COUNTRY_EQUIPMENT_PRIORITY'} elseif ($TransportPriority) {'/DIRON_SUPPLY_TRANSPORT_PRIORITY'} elseif ($AlliedAccess) { '/DIRON_SUPPLY_ALLIES' }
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
    $dll = Join-Path $out "iron_$variant.dll"
    if (Test-Path $dll) { throw "Refusing to overwrite existing DLL: $dll" }
    & cl.exe /nologo /O2 /MT /W4 /WX /utf-8 /EHsc /std:c++20 /LD @options (Join-Path $PSScriptRoot 'supply_motorization_v2_sidecar.cpp') /link bcrypt.lib "/OUT:iron_$variant.dll"
    if ($LASTEXITCODE) { throw 'Supply motorization sidecar compile failed' }
    & cl.exe /nologo /O2 /MT /W4 /WX /utf-8 /EHsc /std:c++20 (Join-Path $PSScriptRoot 'supply_motorization_v2_test_host.cpp') /link bcrypt.lib /OUT:supply_motorization_v2_test_host.exe
    if ($LASTEXITCODE) { throw 'Supply motorization fakehost compile failed' }
    & ./supply_motorization_v2_test_host.exe
    if ($LASTEXITCODE) { throw 'Supply motorization fakehost failed' }
    Write-Output "Built $dll"
} finally { Pop-Location }

