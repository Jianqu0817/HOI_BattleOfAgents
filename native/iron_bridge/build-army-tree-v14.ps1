[CmdletBinding()]
param([string]$VisualStudioDir = '', [string]$OutputDirectory = '', [switch]$OfflineBuild)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
if (!$OutputDirectory) { $OutputDirectory = Join-Path $root 'runs/full_api_20261112/army_organization/build_tree_v14' }
$out = [IO.Path]::GetFullPath($OutputDirectory)
New-Item -ItemType Directory -Force -Path $out | Out-Null

if (!$OfflineBuild) {
    & python (Join-Path $root 'tools/native_pe_inspect.py') --exe 'F:/SteamLibrary/steamapps/common/Hearts of Iron IV/hoi4.exe' pins (Join-Path $PSScriptRoot 'army_tree_v14_sidecar.cpp')
    if ($LASTEXITCODE) { throw 'Actual-PE literal pins failed' }
}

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

$dll = Join-Path $out 'iron_army_tree_v14.dll'
$testHost = Join-Path $out 'army_tree_v14_create_test.exe'
if (Test-Path -LiteralPath $dll) { throw "Refusing to overwrite existing v14 experimental DLL: $dll" }
if (Test-Path -LiteralPath $testHost) { throw "Refusing to overwrite existing v14 fake-memory host: $testHost" }

Push-Location $out
try {
    & cl.exe /nologo /O2 /MT /W4 /WX /utf-8 /EHsc /std:c++20 /LD `
        (Join-Path $PSScriptRoot 'army_tree_v14_sidecar.cpp') `
        (Join-Path $PSScriptRoot 'army_hierarchy_native_reader.cpp') `
        (Join-Path $PSScriptRoot 'army_organization_native_reader.cpp') `
        /link bcrypt.lib /OUT:iron_army_tree_v14.dll
    if ($LASTEXITCODE) { throw 'Army-organization v14 sidecar compile failed' }

    & cl.exe /nologo /O2 /MT /W4 /WX /utf-8 /EHsc /std:c++20 `
        (Join-Path $PSScriptRoot 'army_tree_v14_create_test.cpp') `
        (Join-Path $PSScriptRoot 'army_hierarchy_native_reader.cpp') `
        (Join-Path $PSScriptRoot 'army_organization_native_reader.cpp') `
        /Fe:army_tree_v14_create_test.exe
    if ($LASTEXITCODE) { throw 'Army-organization v14 fake-memory host compile failed' }
    & $testHost
    if ($LASTEXITCODE) { throw 'Army-organization v14 included-sidecar fake-memory host failed' }
    & cl.exe /nologo /O2 /MT /W4 /WX /utf-8 /EHsc /std:c++20 `
        (Join-Path $PSScriptRoot 'army_tree_v14_members_test.cpp') `
        (Join-Path $PSScriptRoot 'army_hierarchy_native_reader.cpp') `
        (Join-Path $PSScriptRoot 'army_organization_native_reader.cpp') `
        /Fe:army_tree_v14_members_test.exe
    if ($LASTEXITCODE) { throw 'Formal14 membership host compile failed' }
    & (Join-Path $out 'army_tree_v14_members_test.exe')
    if ($LASTEXITCODE) { throw 'Formal14 membership host failed' }
    Write-Output "Built $dll"
} finally { Pop-Location }

