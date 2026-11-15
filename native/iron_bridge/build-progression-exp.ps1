[CmdletBinding()]
param(
    [string]$VisualStudioDir = '',
    [string]$OutputDirectory = '',
    [ValidateSet('exp_v2', 'v3', 'v4')][string]$Variant = 'v4'
)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
if (!$OutputDirectory) {
    if ($Variant -eq 'exp_v2') {
        $OutputDirectory = Join-Path $root 'runs/full_api_20261112/progression_exp_v2/out_verified'
    } elseif ($Variant -eq 'v3') {
        $OutputDirectory = Join-Path $root 'runs/full_api_20261112/progression_exp_v3/out'
    } else {
        $OutputDirectory = Join-Path $root 'runs/full_api_20261112/progression_exp_v4/out'
    }
}
$out = [IO.Path]::GetFullPath($OutputDirectory)
New-Item -ItemType Directory -Force -Path $out | Out-Null
if ($Variant -eq 'exp_v2') {
    $version = 2
    $dllName = 'iron_progression_exp_v2.dll'
    $testName = 'command_progression_test.exe'
    $hostName = 'progression_synthetic_host.exe'
} elseif ($Variant -eq 'v3') {
    $version = 3
    $dllName = 'iron_progression_v3.dll'
    $testName = 'command_progression_v3_test.exe'
    $hostName = 'progression_v3_synthetic_host.exe'
} else {
    $version = 4
    $dllName = 'iron_progression_v4.dll'
    $testName = 'command_progression_v4_test.exe'
    $hostName = 'progression_v4_synthetic_host.exe'
}
$defineArgs = @("/DIRON_PROGRESSION_VERSION=$version")
foreach ($name in @($dllName, $testName, $hostName)) {
    $path = Join-Path $out $name
    if (Test-Path -LiteralPath $path) { throw "Refusing to overwrite existing artifact: $path" }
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

$core = Join-Path $PSScriptRoot 'command_progression.cpp'
Push-Location $out
try {
    & cl.exe /nologo /O2 /MT /W4 /WX /utf-8 /EHsc /std:c++20 @defineArgs `
        (Join-Path $PSScriptRoot 'command_progression_test.cpp') $core "/Fe:$testName"
    if ($LASTEXITCODE) { throw 'Progression core test compile failed' }
    & ".\$testName"
    if ($LASTEXITCODE) { throw 'Progression core synthetic assertions failed' }

    & cl.exe /nologo /O2 /MT /W4 /WX /utf-8 /EHsc /std:c++20 @defineArgs `
        (Join-Path $PSScriptRoot 'progression_test_host.cpp') $core `
        /link bcrypt.lib "/OUT:$hostName"
    if ($LASTEXITCODE) { throw 'Progression synthetic host compile failed' }

    & cl.exe /nologo /O2 /MT /W4 /WX /utf-8 /EHsc /std:c++20 @defineArgs /LD `
        (Join-Path $PSScriptRoot 'progression_sidecar.cpp') $core `
        /link bcrypt.lib "/OUT:$dllName"
    if ($LASTEXITCODE) { throw 'Progression sidecar compile failed' }

    Write-Output "Built $dllName, passed $testName, and built $hostName in $out"
} finally { Pop-Location }
