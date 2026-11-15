[CmdletBinding()]
param([string]$VisualStudioDir = '', [string]$OutputDirectory = '')
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
if (!$OutputDirectory) { $OutputDirectory = Join-Path $root 'runs/full_api_20261112/priority5_20261113/logistics_construction_railway_build_v2' }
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
    $dll = Join-Path $out 'iron_logistics_railway_exp_v2.dll'
    if (Test-Path -LiteralPath $dll) { throw "Refusing to overwrite existing DLL: $dll" }
    & cl.exe /nologo /O2 /MT /W4 /WX /utf-8 /EHsc /std:c++20 /LD `
        (Join-Path $PSScriptRoot 'logistics_construction_railway_v2_sidecar.cpp') `
        (Join-Path $PSScriptRoot 'logistics_construction.cpp') `
        (Join-Path $PSScriptRoot 'command_construction.cpp') `
        /link bcrypt.lib /OUT:iron_logistics_railway_exp_v2.dll
    if ($LASTEXITCODE) { throw 'Logistics construction DLL compile failed' }
    & cl.exe /nologo /O2 /MT /W4 /WX /utf-8 /EHsc /std:c++20 `
        (Join-Path $PSScriptRoot 'logistics_construction_railway_v2_engine_test.cpp') `
        (Join-Path $PSScriptRoot 'logistics_construction.cpp') `
        (Join-Path $PSScriptRoot 'command_construction.cpp') `
        /Fe:logistics_construction_railway_engine_test.exe /link bcrypt.lib
    if ($LASTEXITCODE) { throw 'Logistics construction host compile failed' }
    & (Join-Path $out 'logistics_construction_railway_engine_test.exe')
    if ($LASTEXITCODE) { throw 'Logistics construction host failed' }
    Write-Output "Built $dll"
} finally { Pop-Location }
