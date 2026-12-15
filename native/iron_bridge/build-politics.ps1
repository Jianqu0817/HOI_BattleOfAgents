[CmdletBinding()]
param([string]$VisualStudioDir = '', [string]$OutputDirectory = '', [switch]$ValidatedV2, [switch]$Enable1195Writes)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$version = if ($ValidatedV2) { 'v2' } else { 'v1' }
[string[]]$compileDefines = @()
if ($ValidatedV2) { $compileDefines = @('/DIRON_POLITICS_VALIDATED_V2') }
if ($Enable1195Writes) {
    if (!$ValidatedV2) { throw '1.19.5.0 writes require the formal v2 interface' }
    $compileDefines += '/DIRON_POLITICS_1195_WRITES'
}
if (!$OutputDirectory) { $OutputDirectory = Join-Path $root "runs/native-politics-$version" }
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
    $dllName = "iron_politics_$version.dll"
    $dll = Join-Path $out $dllName
    if (Test-Path $dll) { [IO.File]::Open($dll, 'Open', 'ReadWrite', 'None').Dispose() }
    & cl.exe /nologo /O2 /MT /W4 /utf-8 /EHsc /std:c++20 @compileDefines /LD (Join-Path $PSScriptRoot 'politics_sidecar.cpp') (Join-Path $PSScriptRoot 'command_politics.cpp') /link bcrypt.lib "/OUT:$dllName"
    if ($LASTEXITCODE) { throw 'Politics orders sidecar compile failed' }
    & cl.exe /nologo /O2 /MT /W4 /utf-8 /EHsc /std:c++20 @compileDefines (Join-Path $PSScriptRoot 'command_politics_test.cpp') (Join-Path $PSScriptRoot 'command_politics.cpp') /Fe:politics_synthetic_host.exe
    if ($LASTEXITCODE) { throw 'Politics synthetic host compile failed' }
    Write-Output "Built $dll"
} finally { Pop-Location }



