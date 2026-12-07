[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$lih = Join-Path $repo 'vendor\lih'
$python = Join-Path $lih '.venv\Scripts\python.exe'
$portable = Join-Path $repo 'runtime\python\python.exe'
if (Test-Path -LiteralPath $portable) { $python = $portable }
$bin = Join-Path $env:LOCALAPPDATA 'EnforcerHarness\bin'
$launcher = Join-Path $bin 'ehar.exe'
$compiler = Join-Path ([Runtime.InteropServices.RuntimeEnvironment]::GetRuntimeDirectory()) 'csc.exe'

# PowerShell 7 runs on .NET, so use the Windows .NET Framework compiler there too.
if (-not (Test-Path -LiteralPath $compiler)) {
    $compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
}
if (-not (Test-Path -LiteralPath $portable) -and -not (Test-Path -LiteralPath $compiler)) {
    throw 'The Windows .NET Framework 4 compiler is required to build ehar.exe.'
}

# Keep the pinned LiH venv and verified OPA when they are already installed.
if (-not (Test-Path -LiteralPath $python)) {
    uv sync --project $lih --locked
    if ($LASTEXITCODE -ne 0) { throw 'LiH environment setup failed.' }
}
& $python -c 'import jsonschema, pytest'
if ($LASTEXITCODE -ne 0) {
    uv sync --project $lih --locked --inexact
    if ($LASTEXITCODE -ne 0) { throw 'LiH environment update failed.' }
}
if (Test-Path -LiteralPath (Join-Path $lih '.tools\opa.exe')) {
    & $python -c 'import sys; sys.path.insert(0, sys.argv[1]); from lih.logic.opa import binary; binary()' (Join-Path $lih 'src')
} else {
    & $python (Join-Path $lih 'scripts\bootstrap.py')
}
if ($LASTEXITCODE -ne 0) { throw 'OPA validation or setup failed.' }

$nodeHome = $env:EHAR_NODE_HOME
if (Test-Path -LiteralPath $portable) { $nodeHome = Join-Path $repo 'runtime\bin' }
if (-not $nodeHome) {
    $pinned = Join-Path $env:LOCALAPPDATA 'Programs\node-v22.23.5-win-x64'
    if (Test-Path -LiteralPath (Join-Path $pinned 'node.exe')) {
        $nodeHome = $pinned
    } else {
        $node = Get-Command node.exe -ErrorAction SilentlyContinue
        if ($node) { $nodeHome = Split-Path $node.Source -Parent }
    }
}
if (-not $nodeHome -or -not (Test-Path -LiteralPath (Join-Path $nodeHome 'node.exe'))) {
    throw 'Install Node.js 22 or set EHAR_NODE_HOME to its directory, then rerun setup.'
}
$tui = Join-Path $repo 'integrations\hermes\project-tui\dist\entry.js'
if (-not (Test-Path -LiteralPath $tui)) {
    throw "Missing Hermes terminal bundle at $tui. Extract the whole release before installing."
}
if (-not (Get-Command hermes -ErrorAction SilentlyContinue)) {
    Write-Warning 'Install Hermes Agent and put hermes on PATH to run project sessions. The evidence cockpit is available with ehar gui.'
}
$lanes = @('agy','grok','claude','codex') | Where-Object { Get-Command $_ -ErrorAction SilentlyContinue }
if ($lanes) {
    Write-Host "Subscription CLIs found: $($lanes -join ', '). Each uses its own login."
} else {
    Write-Warning 'Install and sign in to at least one subscription CLI (agy, grok, claude or codex) for project work.'
}

New-Item -ItemType Directory -Path $bin -Force | Out-Null
$pending = Join-Path $bin ('ehar-' + [guid]::NewGuid().ToString('N') + '.exe')
$backup = "$pending.previous"
try {
    if (Test-Path -LiteralPath $portable) {
        Copy-Item -LiteralPath (Join-Path $repo 'ehar.exe') -Destination $pending
    } else {
        & $compiler /nologo /target:exe /optimize+ "/out:$pending" (Join-Path $repo 'launcher\Program.cs')
        if ($LASTEXITCODE -ne 0) { throw 'ehar.exe compilation failed.' }
    }
    if (Test-Path -LiteralPath $launcher) {
        try {
            [IO.File]::Replace($pending, $launcher, $backup)
        } catch {
            throw "Could not replace $launcher. Close any running ehar session and retry. $($_.Exception.Message)"
        }
    } else {
        [IO.File]::Move($pending, $launcher)
    }
} finally {
    if (Test-Path -LiteralPath $pending) { Remove-Item -LiteralPath $pending }
    # Windows can keep a replaced launcher mapped until its open terminals exit.
    foreach ($previous in Get-ChildItem -LiteralPath $bin -File -Filter 'ehar-*.exe.previous') {
        if ($previous.Name -match '^ehar-[0-9a-f]{32}\.exe\.previous$') {
            try { Remove-Item -LiteralPath $previous.FullName -ErrorAction Stop }
            catch [System.UnauthorizedAccessException] { Write-Verbose "Previous launcher still in use: $($previous.Name)" }
            catch [System.IO.IOException] { Write-Verbose "Previous launcher still in use: $($previous.Name)" }
        }
    }
}

# Read the stored text, not the expanded one, so entries such as %USERPROFILE%\bin stay variables.
$environmentKey = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey('Environment', $true)
try {
    $userPath = [string]$environmentKey.GetValue('Path', '', [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames)
    $expanded = [Environment]::ExpandEnvironmentVariables($userPath)
    if (($expanded -split ';').TrimEnd('\') -notcontains $bin) {
        $updatedPath = (@($userPath, $bin) | Where-Object { $_ }) -join ';'
        $kind = if ($updatedPath.Contains('%')) { 'ExpandString' } else { 'String' }
        $environmentKey.SetValue('Path', $updatedPath, [Microsoft.Win32.RegistryValueKind]$kind)
        # Writing any user variable broadcasts the change to running programs.
        [Environment]::SetEnvironmentVariable('EHAR_PATH_REFRESH', $null, 'User')
    }
}
finally { $environmentKey.Close() }
if (($env:Path -split ';').TrimEnd('\') -notcontains $bin) {
    $env:Path = "$bin;$env:Path"
}
[Environment]::SetEnvironmentVariable('EHAR_ROOT', $repo, 'User')
[Environment]::SetEnvironmentVariable('EHAR_NODE_HOME', $nodeHome, 'User')
$env:EHAR_ROOT = $repo
$env:EHAR_NODE_HOME = $nodeHome

Write-Host "Installed $launcher"
Write-Host 'Open PowerShell in your project folder and run ehar. Choose an orchestrator in the Enforcer terminal, describe a task, then use /execute to start the reviewed plan.'
