[CmdletBinding()]
param([string]$VisualStudioDir = '', [string]$OutputDirectory = '', [switch]$Engagement, [switch]$RepairOrder, [switch]$Movement, [switch]$ShipRepair, [switch]$DockQueue, [switch]$DockQueueLast, [switch]$DockReturn, [switch]$RepairOrderPort)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
if (([int]$Engagement.IsPresent+[int]$RepairOrder.IsPresent+[int]$Movement.IsPresent+[int]$ShipRepair.IsPresent+[int]$DockQueue.IsPresent+[int]$DockQueueLast.IsPresent+[int]$DockReturn.IsPresent+[int]$RepairOrderPort.IsPresent) -gt 1) { throw 'Choose one independent naval module' }
$variant = if ($RepairOrderPort) {'navy_repair_port_v2'} elseif ($DockReturn) {'navy_dock_return_v2'} elseif ($DockQueueLast) {'navy_dock_queue_v5'} elseif ($DockQueue) {'navy_dock_queue_v2'} elseif ($ShipRepair) {'navy_ship_repair_v2'} elseif ($Movement) {'navy_movement_v3'} elseif ($RepairOrder) {'navy_repair_order_v2'} elseif ($Engagement) {'navy_engagement_v2'} else {'navy_operations_v6b'}
if (!$OutputDirectory) { $OutputDirectory = Join-Path $root ('runs/native-'+$variant.Replace('_','-')) }
[string[]]$options = if ($RepairOrderPort) { '/DIRON_NAVY_REPAIR_ORDER'; '/DIRON_NAVY_REPAIR_PORT' } elseif ($DockReturn) { '/DIRON_NAVY_DOCK_QUEUE'; '/DIRON_NAVY_DOCK_RETURN' } elseif ($DockQueueLast) { '/DIRON_NAVY_DOCK_QUEUE'; '/DIRON_NAVY_DOCK_LAST' } elseif ($DockQueue) { '/DIRON_NAVY_DOCK_QUEUE' } elseif ($ShipRepair) { '/DIRON_NAVY_SHIP_REPAIR' } elseif ($Movement) { '/DIRON_NAVY_MOVEMENT' } elseif ($RepairOrder) { '/DIRON_NAVY_REPAIR_ORDER' } elseif ($Engagement) { '/DIRON_NAVY_ENGAGEMENT' }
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
    & cl.exe /nologo /O2 /MT /W4 /WX /utf-8 /EHsc /std:c++20 /LD @options (Join-Path $PSScriptRoot 'navy_operations_v6b_sidecar.cpp') /link bcrypt.lib "/OUT:iron_$variant.dll"
    if ($LASTEXITCODE) { throw 'Air/navy sidecar compile failed' }
    & cl.exe /nologo /O2 /MT /W4 /WX /utf-8 /EHsc /std:c++20 (Join-Path $PSScriptRoot 'navy_operations_v6b_engine_test.cpp') /link bcrypt.lib /OUT:navy_operations_v6b_engine_test.exe
    if ($LASTEXITCODE) { throw 'Air operations fakehost compile failed' }
    & ./navy_operations_v6b_engine_test.exe
    if ($LASTEXITCODE) { throw 'Air operations fakehost failed' }
    Write-Output "Built $dll"
} finally { Pop-Location }
