[CmdletBinding()]
param([string]$VisualStudioDir = '', [string]$OutputDirectory = '', [ValidateSet(1,2)][int]$InterfaceVersion=1)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
if (!$OutputDirectory) { $OutputDirectory = Join-Path $root ('runs/full_api_20261112/research_extension/build_v'+$InterfaceVersion) }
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
$dllName = if($InterfaceVersion -eq 2){'iron_research_replace_v2.dll'}else{'iron_research_replace_exp_v1.dll'}
Push-Location $out
try {
    if(Test-Path -LiteralPath $dllName){throw 'Refusing to overwrite existing research replacement DLL'}
    & cl.exe /nologo /O2 /MT /W4 /utf-8 /EHsc /std:c++20 /DIRON_RESEARCH_REPLACE=1 ("/DIRON_RESEARCH_REPLACE_VERSION=$InterfaceVersion") /LD (Join-Path $PSScriptRoot 'research_replace_sidecar.cpp') (Join-Path $PSScriptRoot 'command_research_focus.cpp') /link bcrypt.lib ("/OUT:$dllName")
    if($LASTEXITCODE){throw 'Research replacement compile failed'}
    & cl.exe /nologo /O2 /MT /W4 /utf-8 /EHsc /std:c++20 /DIRON_RESEARCH_REPLACE=1 (Join-Path $PSScriptRoot 'research_replace_test_host.cpp') (Join-Path $PSScriptRoot 'command_research_focus.cpp') /Fe:research_replace_test_host.exe
    if($LASTEXITCODE){throw 'Research replacement host compile failed'}
} finally {Pop-Location}
