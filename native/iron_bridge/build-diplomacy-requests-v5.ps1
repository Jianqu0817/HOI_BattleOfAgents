[CmdletBinding()]
param([string]$VisualStudioDir = '', [string]$OutputDirectory = '', [switch]$OfflineBuild, [switch]$GarrisonProbe, [switch]$GarrisonSend, [switch]$ConditionalPeaceProbe, [switch]$ConditionalPeaceSend)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$exe = 'F:\SteamLibrary\steamapps\common\Hearts of Iron IV\hoi4.exe'
if (!$OutputDirectory) { $OutputDirectory = Join-Path $root 'runs/full_api_20261112/diplomacy_requests/build-v5' }
$out = [IO.Path]::GetFullPath($OutputDirectory)
if (($ConditionalPeaceProbe -or $ConditionalPeaceSend) -and ($GarrisonProbe -or $GarrisonSend)) { throw 'Build one optional operation per sidecar' }
$name = if ($ConditionalPeaceSend) {'iron_conditional_peace_v1.dll'} elseif ($ConditionalPeaceProbe) {'iron_conditional_peace_exp_v1.dll'} elseif ($GarrisonSend) {'iron_garrison_support_v1.dll'} elseif ($GarrisonProbe) {'iron_garrison_support_exp_v2.dll'} else {'iron_diplomacy_requests_v5.dll'}
$dll = Join-Path $out $name
$testHost = Join-Path $out 'diplomacy_requests_v5_test_host.exe'
if ((Test-Path -LiteralPath $dll) -or (Test-Path -LiteralPath $testHost)) {
    throw "Build outputs already exist. Select a fresh -OutputDirectory; loaded artifacts must never be overwritten: $out"
}
New-Item -ItemType Directory -Force -Path $out | Out-Null

if (!$OfflineBuild) {
    if (!(Test-Path -LiteralPath $exe)) { throw "Pinned game executable not found: $exe" }
    $pinOutput = & python (Join-Path $root 'tools/native_pe_inspect.py') --exe $exe pins (Join-Path $PSScriptRoot 'diplomacy_requests_v5_sidecar.cpp')
    if ($LASTEXITCODE -ne 0) { throw 'Actual-PE literal pin verification failed' }
    $pinOutput | Out-Host
} else {
    Write-Output 'OfflineBuild: compiling DLL and synthetic host only; actual-PE file validation not performed. DLL runtime hash and pins remain mandatory.'
}

$reuseToolchain = !$VisualStudioDir -and $env:VSCMD_ARG_TGT_ARCH -eq 'x64' -and $env:VCToolsInstallDir -and (Get-Command cl.exe -ErrorAction SilentlyContinue)
if (!$reuseToolchain) {
    if (!$VisualStudioDir) {
        $vswhere = Join-Path ([Environment]::GetFolderPath('ProgramFilesX86')) 'Microsoft Visual Studio/Installer/vswhere.exe'
        $VisualStudioDir = & $vswhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
    }
    if (!$VisualStudioDir) { throw 'Visual Studio C++ tools required' }
    $vcvars = Join-Path $VisualStudioDir 'VC/Auxiliary/Build/vcvars64.bat'
    foreach ($line in (& $env:ComSpec /d /c ('call "' + $vcvars + '" >nul 2>&1 && set'))) {
        if ($line -match '^([^=]+)=(.*)$') {
            [Environment]::SetEnvironmentVariable($matches[1], $matches[2], 'Process')
        }
    }
    if ($LASTEXITCODE) { throw 'vcvars64 failed' }
}

Push-Location $out
try {
    [string[]]$defines = @()
    if ($GarrisonProbe -or $GarrisonSend) { $defines += '/DIRON_GARRISON_SUPPORT_PROBE' }
    if ($GarrisonSend) { $defines += '/DIRON_GARRISON_SUPPORT_SEND' }
    if ($ConditionalPeaceProbe -or $ConditionalPeaceSend) { $defines += '/DIRON_CONDITIONAL_PEACE_PROBE' }
    if ($ConditionalPeaceSend) { $defines += '/DIRON_CONDITIONAL_PEACE_SEND' }
    & cl.exe /nologo /O2 /MT /W4 /WX /utf-8 /EHsc /std:c++20 /LD @defines (Join-Path $PSScriptRoot 'diplomacy_requests_v5_sidecar.cpp') (Join-Path $PSScriptRoot 'command_diplomacy_requests_v5.cpp') /link bcrypt.lib "/OUT:$name"
    if ($LASTEXITCODE) { throw 'Diplomacy requests v5 sidecar compile failed' }

    & cl.exe /nologo /O2 /MT /W4 /WX /utf-8 /EHsc /std:c++20 (Join-Path $PSScriptRoot 'diplomacy_requests_v5_test_host.cpp') (Join-Path $PSScriptRoot 'command_diplomacy_requests_v5.cpp') /link bcrypt.lib /OUT:diplomacy_requests_v5_test_host.exe
    if ($LASTEXITCODE) { throw 'Diplomacy requests v5 regression host compile failed' }
    $hostOutput = & (Join-Path $out 'diplomacy_requests_v5_test_host.exe')
    if ($LASTEXITCODE) { throw 'Diplomacy requests v5 regression host failed' }
    $hostOutput | Out-Host
    Write-Output "Built $dll"
} finally {
    Pop-Location
}
