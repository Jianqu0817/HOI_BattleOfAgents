[CmdletBinding()]
param([string]$VisualStudioDir = '', [string]$OutputDirectory = '', [switch]$OfflineBuild)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$exe = 'F:\SteamLibrary\steamapps\common\Hearts of Iron IV\hoi4.exe'
if (!$OutputDirectory) { $OutputDirectory = Join-Path $root 'runs/full_api_20261112/military_access_revoke/build-v1' }
$out = [IO.Path]::GetFullPath($OutputDirectory)
$dll = Join-Path $out 'iron_military_access_revoke_v1.dll'
$testHost = Join-Path $out 'military_access_revoke_v1_test_host.exe'
if ((Test-Path -LiteralPath $dll) -or (Test-Path -LiteralPath $testHost)) {
    throw "Build outputs already exist. Select a fresh -OutputDirectory; loaded artifacts must never be overwritten: $out"
}
New-Item -ItemType Directory -Force -Path $out | Out-Null

if (!$OfflineBuild) {
    if (!(Test-Path -LiteralPath $exe)) { throw "Pinned game executable not found: $exe" }
    $pinOutput = & python (Join-Path $root 'tools/native_pe_inspect.py') --exe $exe pins (Join-Path $PSScriptRoot 'military_access_revoke_v1_sidecar.cpp')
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
    & cl.exe /nologo /O2 /MT /W4 /WX /utf-8 /EHsc /std:c++20 /LD (Join-Path $PSScriptRoot 'military_access_revoke_v1_sidecar.cpp') /link bcrypt.lib /OUT:iron_military_access_revoke_v1.dll
    if ($LASTEXITCODE) { throw 'Military access revoke v1 sidecar compile failed' }

    & cl.exe /nologo /O2 /MT /W4 /WX /utf-8 /EHsc /std:c++20 (Join-Path $PSScriptRoot 'military_access_revoke_v1_test_host.cpp') /link bcrypt.lib /OUT:military_access_revoke_v1_test_host.exe
    if ($LASTEXITCODE) { throw 'Military access revoke v1 regression host compile failed' }
    $hostOutput = & (Join-Path $out 'military_access_revoke_v1_test_host.exe')
    if ($LASTEXITCODE) { throw 'Military access revoke v1 regression host failed' }
    $hostOutput | Out-Host
    Write-Output "Built $dll"
} finally {
    Pop-Location
}
