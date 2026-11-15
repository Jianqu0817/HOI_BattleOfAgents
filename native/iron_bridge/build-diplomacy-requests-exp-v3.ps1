[CmdletBinding()]
param([string]$VisualStudioDir = '', [string]$OutputDirectory = '')
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$exe = 'F:\SteamLibrary\steamapps\common\Hearts of Iron IV\hoi4.exe'
if (!$OutputDirectory) { $OutputDirectory = Join-Path $root 'runs/full_api_20261112/diplomacy_requests/build-v3' }
$out = [IO.Path]::GetFullPath($OutputDirectory)
New-Item -ItemType Directory -Force -Path $out | Out-Null

if (!(Test-Path -LiteralPath $exe)) { throw "Pinned game executable not found: $exe" }
$pinOutput = & python (Join-Path $root 'tools/native_pe_inspect.py') --exe $exe pins (Join-Path $PSScriptRoot 'diplomacy_requests_v3_sidecar.cpp')
if ($LASTEXITCODE -ne 0) { throw 'Actual-PE literal pin verification failed' }
$pinOutput | Out-Host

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
    $dll = Join-Path $out 'iron_diplomacy_requests_exp_v3.dll'
    if (Test-Path -LiteralPath $dll) { [IO.File]::Open($dll, 'Open', 'ReadWrite', 'None').Dispose() }
    & cl.exe /nologo /O2 /MT /W4 /WX /utf-8 /EHsc /std:c++20 /LD (Join-Path $PSScriptRoot 'diplomacy_requests_v3_sidecar.cpp') (Join-Path $PSScriptRoot 'command_diplomacy_requests_v3.cpp') /link bcrypt.lib /OUT:iron_diplomacy_requests_exp_v3.dll
    if ($LASTEXITCODE) { throw 'Diplomacy requests v3 sidecar compile failed' }

    & cl.exe /nologo /O2 /MT /W4 /WX /utf-8 /EHsc /std:c++20 (Join-Path $PSScriptRoot 'diplomacy_requests_v3_test_host.cpp') (Join-Path $PSScriptRoot 'command_diplomacy_requests_v3.cpp') /link bcrypt.lib /OUT:diplomacy_requests_v3_test_host.exe
    if ($LASTEXITCODE) { throw 'Diplomacy requests v3 regression host compile failed' }
    $hostOutput = & (Join-Path $out 'diplomacy_requests_v3_test_host.exe')
    if ($LASTEXITCODE) { throw 'Diplomacy requests v3 regression host failed' }
    $hostOutput | Out-Host
    Write-Output "Built $dll"
} finally {
    Pop-Location
}
