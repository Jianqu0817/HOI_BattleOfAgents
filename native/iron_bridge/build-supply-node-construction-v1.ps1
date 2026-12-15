[CmdletBinding()]
param([string]$VisualStudioDir = '', [string]$OutputDirectory = '')
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
if (!$OutputDirectory) { $OutputDirectory = Join-Path $root 'runs/api_completion_20261126/supply_node_construction/build_v1' }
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
    $dll = Join-Path $out 'iron_supply_node_construction_v1.dll'
    if (Test-Path -LiteralPath $dll) { throw "Refusing to overwrite existing DLL: $dll" }
    & cl.exe /nologo /O2 /MT /W4 /WX /utf-8 /EHsc /std:c++20 /LD /DIRON_SUPPLY_NODE_CONSTRUCTION_V1 `
        (Join-Path $PSScriptRoot 'province_construction_v1_sidecar.cpp') `
        (Join-Path $PSScriptRoot 'logistics_construction.cpp') `
        (Join-Path $PSScriptRoot 'command_construction.cpp') `
        /link bcrypt.lib /OUT:iron_supply_node_construction_v1.dll
    if ($LASTEXITCODE) { throw 'Supply node construction DLL compile failed' }
    Write-Output "Built $dll"
} finally { Pop-Location }
