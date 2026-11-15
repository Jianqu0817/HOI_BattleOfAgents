[CmdletBinding()]
param([string]$VisualStudioDir = '', [string]$OutputDirectory = '')
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
if (!$OutputDirectory) { $OutputDirectory = Join-Path $root 'runs/war_agenda_20261114/tooltip_probe_build_v1' }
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
    $dll = Join-Path $out 'iron_tooltip_probe_v1.dll'
    if (Test-Path $dll) { [IO.File]::Open($dll, 'Open', 'ReadWrite', 'None').Dispose() }
    & cl.exe /nologo /O2 /MT /W4 /WX /utf-8 /EHsc /std:c++20 /LD (Join-Path $PSScriptRoot 'tooltip_probe_v1_sidecar.cpp') /link bcrypt.lib /OUT:iron_tooltip_probe_v1.dll
    if ($LASTEXITCODE) { throw 'Tooltip companion compile failed' }
    & cl.exe /nologo /O2 /MT /W4 /WX /utf-8 /EHsc /std:c++20 (Join-Path $PSScriptRoot 'tooltip_probe_v1_test_host.cpp') /link bcrypt.lib /OUT:tooltip_probe_v1_test_host.exe
    if ($LASTEXITCODE) { throw 'Tooltip synthetic host compile failed' }
    & .\tooltip_probe_v1_test_host.exe
    if ($LASTEXITCODE) { throw 'Tooltip synthetic checks failed' }
    Write-Output "Built $dll"
} finally { Pop-Location }

