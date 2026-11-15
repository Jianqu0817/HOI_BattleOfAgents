[CmdletBinding()]
param([string]$VisualStudioDir = '', [string]$OutputDirectory = '', [switch]$OfflineBuild)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
if (!$OutputDirectory) {
    $stamp = Get-Date -Format 'yyyyMMdd_HHmmss_fff'
    $OutputDirectory = Join-Path $root ("runs/full_api_20261112/production_v17_formal/build_$stamp/out")
}
$out = [IO.Path]::GetFullPath($OutputDirectory)
New-Item -ItemType Directory -Force -Path $out | Out-Null

if (!$OfflineBuild) {
    & python (Join-Path $root 'tools/native_pe_inspect.py') --exe 'F:/SteamLibrary/steamapps/common/Hearts of Iron IV/hoi4.exe' pins (Join-Path $PSScriptRoot 'production_discovery_v10_sidecar.cpp')
    if ($LASTEXITCODE) { throw 'Actual-PE literal pins failed' }
    & python (Join-Path $root 'tools/native_pe_inspect.py') --exe 'F:/SteamLibrary/steamapps/common/Hearts of Iron IV/hoi4.exe' pins (Join-Path $PSScriptRoot 'production_lifecycle_sidecar.cpp')
    if ($LASTEXITCODE) { throw 'Lifecycle literal pins failed' }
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

Push-Location $out
try {
    $dll = Join-Path $out 'iron_production_v17.dll'
    $hostExe = Join-Path $out 'production_v17_host.exe'
    $map = Join-Path $out 'iron_production_v17.map'
    if (Test-Path -LiteralPath $dll) { throw "Refusing to overwrite existing DLL: $dll" }
    if (Test-Path -LiteralPath $hostExe) { throw "Refusing to overwrite existing host: $hostExe" }

    & cl.exe /nologo /O2 /MT /W4 /WX /utf-8 /EHsc /std:c++20 /LD `
        /DIRON_PRODUCTION_LIFECYCLE_VERSION=17 /DIRON_PRODUCTION_DISCOVERY_VERSION=17 `
        (Join-Path $PSScriptRoot 'production_discovery_v10_sidecar.cpp') `
        (Join-Path $PSScriptRoot 'command_production_lifecycle.cpp') `
        /link bcrypt.lib ("/MAP:" + $map) /OUT:iron_production_v17.dll
    if ($LASTEXITCODE) { throw 'Production v17 formal DLL compile failed' }

    & cl.exe /nologo /O2 /MT /W4 /WX /utf-8 /EHsc /std:c++20 `
        /DIRON_PRODUCTION_LIFECYCLE_HOST=1 /DIRON_PRODUCTION_LIFECYCLE_VERSION=17 /DIRON_PRODUCTION_DISCOVERY_VERSION=17 /DIRON_PRODUCTION_DISCOVERY_V10=1 `
        (Join-Path $PSScriptRoot 'production_lifecycle_test_host.cpp') `
        (Join-Path $PSScriptRoot 'command_production_lifecycle.cpp') `
        /Fe:production_v17_host.exe
    if ($LASTEXITCODE) { throw 'Production v17 actual-sidecar host compile failed' }
    Write-Output "Built $dll and $map"
} finally { Pop-Location }
