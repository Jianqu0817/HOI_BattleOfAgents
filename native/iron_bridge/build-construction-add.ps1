[CmdletBinding()]
param([string]$VisualStudioDir = '', [string]$OutputDirectory = '')
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
if (!$OutputDirectory) { $OutputDirectory = Join-Path $root 'runs/full_api_20261112/construction/sol/build_v5' }
$out = [IO.Path]::GetFullPath($OutputDirectory)
New-Item -ItemType Directory -Force -Path $out | Out-Null

$reuseToolchain = !$VisualStudioDir -and $env:VSCMD_ARG_TGT_ARCH -eq 'x64' -and
    $env:VCToolsInstallDir -and (Get-Command cl.exe -ErrorAction SilentlyContinue)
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
    $dll = Join-Path $out 'iron_construction_add_v5.dll'
    if (Test-Path -LiteralPath $dll) { throw "Refusing to overwrite existing DLL: $dll" }
    & cl.exe /nologo /O2 /MT /W4 /WX /utf-8 /EHsc /std:c++20 /LD `
        /DIRON_CONSTRUCTION_ADD_VERSION=5 `
        (Join-Path $PSScriptRoot 'construction_add_sidecar.cpp') `
        (Join-Path $PSScriptRoot 'command_construction_add.cpp') `
        (Join-Path $PSScriptRoot 'command_construction.cpp') `
        /link bcrypt.lib /OUT:iron_construction_add_v5.dll
    if ($LASTEXITCODE) { throw 'Construction-add experimental sidecar compile failed' }

    & cl.exe /nologo /O2 /MT /W4 /WX /utf-8 /EHsc /std:c++20 `
        /DIRON_CONSTRUCTION_ADD_VERSION=5 `
        (Join-Path $PSScriptRoot 'construction_add_engine_test.cpp') `
        (Join-Path $PSScriptRoot 'command_construction_add.cpp') `
        (Join-Path $PSScriptRoot 'command_construction.cpp') `
        /Fe:construction_add_engine_test.exe /link bcrypt.lib
    if ($LASTEXITCODE) { throw 'Construction-add fake-memory engine host compile failed' }
    & cl.exe /nologo /O2 /MT /W4 /WX /utf-8 /EHsc /std:c++20 `
        /DIRON_CONSTRUCTION_ADD_VERSION=5 `
        (Join-Path $PSScriptRoot 'construction_add_v5_test_host.cpp') `
        (Join-Path $PSScriptRoot 'command_construction_add.cpp') `
        (Join-Path $PSScriptRoot 'command_construction.cpp') `
        /Fe:construction_add_v5_test_host.exe /link bcrypt.lib
    if ($LASTEXITCODE) { throw 'Construction-add formal v5 protocol host compile failed' }
    & (Join-Path $out 'construction_add_engine_test.exe')
    if ($LASTEXITCODE) { throw 'Construction-add actual-sidecar engine host failed' }
    Write-Output "Built $dll"
} finally { Pop-Location }
