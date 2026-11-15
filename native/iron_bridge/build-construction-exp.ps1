[CmdletBinding()]
param(
    [string]$VisualStudioDir = '',
    [string]$OutputDirectory = '',
    [ValidateSet('exp_v1', 'queue_v2')][string]$Variant = 'exp_v1'
)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$folder = if ($Variant -eq 'exp_v1') { 'out_v1' } else { 'out_v2' }
$dllName = if ($Variant -eq 'exp_v1') { 'iron_construction_exp_v1.dll' } else { 'iron_construction_v2.dll' }
$defineArgs = @()
if ($Variant -eq 'queue_v2') { $defineArgs = @('/DIRON_CONSTRUCTION_V2') }
if (!$OutputDirectory) { $OutputDirectory = Join-Path $root "runs/full_api_20261112/construction/$folder" }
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
    $dll = Join-Path $out $dllName
    if (Test-Path -LiteralPath $dll) { throw "Refusing to overwrite existing DLL: $dll" }
    & cl.exe /nologo /O2 /MT /W4 /utf-8 /EHsc /std:c++20 @defineArgs /LD `
        (Join-Path $PSScriptRoot 'construction_sidecar.cpp') `
        (Join-Path $PSScriptRoot 'command_construction.cpp') `
        /link bcrypt.lib "/OUT:$dllName"
    if ($LASTEXITCODE) { throw 'Construction experimental sidecar compile failed' }

    & cl.exe /nologo /O2 /MT /W4 /utf-8 /EHsc /std:c++20 @defineArgs `
        (Join-Path $PSScriptRoot 'command_construction_test.cpp') `
        (Join-Path $PSScriptRoot 'command_construction.cpp') `
        /Fe:construction_synthetic_host.exe
    if ($LASTEXITCODE) { throw 'Construction synthetic host compile failed' }
    Write-Output "Built $dll"
} finally { Pop-Location }
