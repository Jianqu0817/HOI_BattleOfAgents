[CmdletBinding()]
param([string]$VisualStudioDir = '', [string]$OutputDirectory = '', [ValidateSet(1,2)][int]$InterfaceVersion = 2, [switch]$FocusLiveValidated = $true, [switch]$Enable1195Writes)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
if ($Enable1195Writes -and $InterfaceVersion -ne 2) { throw '1.19.5.0 writes require the formal v2 interface' }
if (!$OutputDirectory) { $OutputDirectory = Join-Path $root ('runs/native-research-focus-v1-release-v' + $InterfaceVersion) }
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
    $dllName = 'iron_research_focus_v' + $InterfaceVersion + '.dll'
    $dll = Join-Path $out $dllName
    $focusValidated = [int][bool]$FocusLiveValidated
    $defines = @(('/DIRON_RESEARCH_FOCUS_VERSION=' + $InterfaceVersion), ('/DIRON_RESEARCH_FOCUS_FOCUS_VALIDATED=' + $focusValidated), ('/DIRON_RESEARCH_FOCUS_1195_WRITES=' + [int][bool]$Enable1195Writes))
    if (Test-Path $dll) { [IO.File]::Open($dll, 'Open', 'ReadWrite', 'None').Dispose() }
    & cl.exe /nologo /O2 /MT /W4 /utf-8 /EHsc /std:c++20 /LD $defines (Join-Path $PSScriptRoot 'research_focus_sidecar.cpp') (Join-Path $PSScriptRoot 'command_research_focus.cpp') /link bcrypt.lib ("/OUT:" + $dllName)
    if ($LASTEXITCODE) { throw 'Research/focus sidecar compile failed' }
    & cl.exe /nologo /O2 /MT /W4 /utf-8 /EHsc /std:c++20 /I $PSScriptRoot (Join-Path $PSScriptRoot 'research_focus_test_host.cpp') (Join-Path $PSScriptRoot 'command_research_focus.cpp') /link /OUT:research_focus_test_host.exe
    if ($LASTEXITCODE) { throw 'Research/focus synthetic host compile failed' }
    & cl.exe /nologo /O2 /MT /W4 /utf-8 /EHsc /std:c++20 $defines /I $PSScriptRoot (Join-Path $PSScriptRoot 'research_focus_status_test.cpp') (Join-Path $PSScriptRoot 'command_research_focus.cpp') /link bcrypt.lib /OUT:research_focus_status_test.exe
    if ($LASTEXITCODE) { throw 'Research/focus capability test compile failed' }
    Write-Output "Built $dll"
} finally { Pop-Location }





