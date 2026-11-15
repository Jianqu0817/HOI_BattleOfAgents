[CmdletBinding()]
param([string]$VisualStudioDir = '', [string]$OutputDirectory = '',
      [string]$GameExecutable = 'F:\SteamLibrary\steamapps\common\Hearts of Iron IV\hoi4.exe')
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
if (!$OutputDirectory) { $OutputDirectory = Join-Path $root 'runs/native-events-v5-final-experiment' }
$out = [IO.Path]::GetFullPath($OutputDirectory)
New-Item -ItemType Directory -Force -Path $out | Out-Null
$dll = Join-Path $out 'iron_events_choice_v5.dll'
$stagingDll = Join-Path $out 'iron_events_choice_v5.staging.dll'
if (Test-Path -LiteralPath $dll) {
    throw "Refusing to overwrite an existing v5 module; select a fresh OutputDirectory: $dll"
}
if (!(Test-Path -LiteralPath $GameExecutable -PathType Leaf)) {
    throw "Pinned game executable is unavailable for source-pin verification: $GameExecutable"
}

# Pin verification reads the actual offline PE; no game process is opened.
& python (Join-Path $root 'tools/native_pe_inspect.py') --exe $GameExecutable pins `
    (Join-Path $PSScriptRoot 'event_choice_sidecar.cpp')
if ($LASTEXITCODE) { throw 'Event v5 literal pins do not match the pinned executable' }

$reuseToolchain = !$VisualStudioDir -and $env:VSCMD_ARG_TGT_ARCH -eq 'x64' -and
    $env:VCToolsInstallDir -and (Get-Command cl.exe -ErrorAction SilentlyContinue)
if (!$reuseToolchain) {
    if (!$VisualStudioDir) {
        $vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio/Installer/vswhere.exe'
        $VisualStudioDir = & $vswhere -latest -products '*' -requires `
            Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
    }
    if (!$VisualStudioDir) { throw 'Visual Studio C++ tools required' }
    $vcvars = Join-Path $VisualStudioDir 'VC/Auxiliary/Build/vcvars64.bat'
    foreach ($line in (& $env:ComSpec /d /c ('call "' + $vcvars + '" >nul 2>&1 && set'))) {
        if ($line -match '^([^=]+)=(.*)$') {
            [Environment]::SetEnvironmentVariable($matches[1], $matches[2], 'Process')
        }
    }
    if ($LASTEXITCODE) { throw 'vcvars64 failed' }
}

Push-Location $out
try {
    & cl.exe /nologo /O2 /MT /W4 /WX /utf-8 /EHsc /std:c++20 `
        (Join-Path $PSScriptRoot 'event_choice_test.cpp') /link /OUT:event_choice_test.exe
    if ($LASTEXITCODE) { throw 'Registered event-choice contract test compile failed' }
    & .\event_choice_test.exe
    if ($LASTEXITCODE) { throw 'Registered event-choice contract tests failed' }

    & cl.exe /nologo /O2 /MT /W4 /WX /utf-8 /EHsc /std:c++20 /I $PSScriptRoot `
        (Join-Path $PSScriptRoot 'event_choice_test_host.cpp') /link bcrypt.lib /OUT:event_choice_test_host.exe
    if ($LASTEXITCODE) { throw 'Registered event-choice synthetic host compile failed' }
    & .\event_choice_test_host.exe
    if ($LASTEXITCODE) { throw 'Registered event-choice synthetic host failed' }

    & cl.exe /nologo /O2 /MT /W4 /WX /utf-8 /EHsc /std:c++20 /I $PSScriptRoot `
        (Join-Path $PSScriptRoot 'event_choice_v5_test_host.cpp') /link bcrypt.lib `
        /OUT:event_choice_v5_test_host.exe
    if ($LASTEXITCODE) { throw 'No-window event-choice v5 synthetic host compile failed' }
    & .\event_choice_v5_test_host.exe
    if ($LASTEXITCODE) { throw 'No-window event-choice v5 synthetic host failed' }

    & cl.exe /nologo /O2 /MT /W4 /WX /utf-8 /EHsc /std:c++20 /DIRON_EVENTS_VERSION=5 /LD `
        (Join-Path $PSScriptRoot 'event_choice_sidecar.cpp') /link bcrypt.lib /OUT:iron_events_choice_v5.staging.dll
    if ($LASTEXITCODE) { throw 'Generic event-choice v5 sidecar compile failed' }
    if (Test-Path -LiteralPath $dll) {
        throw "A v5 module appeared during build; preserving it and refusing replacement: $dll"
    }
    Move-Item -LiteralPath $stagingDll -Destination $dll

    Write-Output "Built experimental v5 module $dll"
} finally { Pop-Location }
