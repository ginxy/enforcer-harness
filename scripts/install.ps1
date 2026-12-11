[CmdletBinding()]
param(
    [string]$CommandName = 'ehar',
    [switch]$ShortcutOnly
)

$ErrorActionPreference = 'Stop'
$prioritizeBin = ($CommandName -eq 'ehar')
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$lih = Join-Path $repo 'vendor\lih'
$python = Join-Path $lih '.venv\Scripts\python.exe'
$portable = Join-Path $repo 'runtime\python\python.exe'
if (Test-Path -LiteralPath $portable) { $python = $portable }
$bin = Join-Path $env:LOCALAPPDATA 'EnforcerHarness\bin'
$launcher = Join-Path $bin ($CommandName + '.exe')
$compiler = Join-Path ([Runtime.InteropServices.RuntimeEnvironment]::GetRuntimeDirectory()) 'csc.exe'

# PowerShell 7 runs on .NET, so use the Windows .NET Framework compiler there too.
if (-not (Test-Path -LiteralPath $compiler)) {
    $compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
}
if (-not (Test-Path -LiteralPath $portable) -and -not (Test-Path -LiteralPath $compiler)) {
    throw 'The Windows .NET Framework 4 compiler is required to build the launcher executable.'
}
if ($ShortcutOnly -and -not (Test-Path -LiteralPath $compiler)) {
    throw 'The Windows .NET Framework 4 compiler is required to build the launcher executable.'
}

# Keep the pinned LiH venv and verified OPA when they are already installed.
# -ShortcutOnly only retargets the launcher and the user Path.
if (-not $ShortcutOnly -and -not (Test-Path -LiteralPath $python)) {
    uv sync --project $lih --locked
    if ($LASTEXITCODE -ne 0) { throw 'LiH environment setup failed.' }
}
if (-not $ShortcutOnly) {
& $python -c "import importlib.metadata as m, jsonschema, pytest, textual, rich; v = lambda n: tuple(int(p) for p in m.version(n).split('.')[:2]); assert v('textual') >= (8, 0) and v('rich') >= (15, 0)"
if ($LASTEXITCODE -ne 0) {
    uv sync --project $lih --locked --inexact
    uv pip install --python $python 'textual>=8.0.0' 'rich>=15.0.0'
    if ($LASTEXITCODE -ne 0) { throw 'Enforcer v2 Python environment update failed.' }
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
$lanes = @('agy','grok','claude','codex') | Where-Object { Get-Command $_ -ErrorAction SilentlyContinue }
if ($lanes) {
    Write-Host "Subscription CLIs found: $($lanes -join ', '). Each uses its own login."
} else {
    Write-Warning 'Install and sign in to at least one subscription CLI (agy, grok, claude or codex) for project work.'
}
}

New-Item -ItemType Directory -Path $bin -Force | Out-Null
$pending = Join-Path $bin ('ehar-' + [guid]::NewGuid().ToString('N') + '.exe')
$backup = "$pending.previous"
try {
    if ((-not $ShortcutOnly) -and (Test-Path -LiteralPath $portable)) {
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

function Test-SameInstallDir([string]$Entry, [string]$Target) {
    if ([string]::IsNullOrWhiteSpace($Entry)) { return $false }
    $left = [Environment]::ExpandEnvironmentVariables($Entry).TrimEnd('\', '/')
    $right = $Target.TrimEnd('\', '/')
    return [string]::Equals($left, $right, [StringComparison]::OrdinalIgnoreCase)
}

# Read the stored text, not the expanded one, so entries such as %USERPROFILE%\bin stay variables.
$environmentKey = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey('Environment', $true)
try {
    $userPath = [string]$environmentKey.GetValue('Path', '', [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames)
    if ($prioritizeBin) {
        $parts = @()
        if ($userPath) { $parts = @($userPath -split ';' | Where-Object { $_ -ne '' }) }
        $kept = New-Object System.Collections.Generic.List[string]
        $binEntry = $bin
        $seenBin = $false
        foreach ($entry in $parts) {
            if (Test-SameInstallDir $entry $bin) {
                if (-not $seenBin) { $binEntry = $entry; $seenBin = $true }
            } else {
                [void]$kept.Add($entry)
            }
        }
        $updatedParts = New-Object System.Collections.Generic.List[string]
        [void]$updatedParts.Add($binEntry)
        foreach ($entry in $kept) { [void]$updatedParts.Add($entry) }
        $updatedPath = [string]::Join(';', $updatedParts.ToArray())
        $kind = if ($updatedPath.Contains('%')) { 'ExpandString' } else { 'String' }
        $environmentKey.SetValue('Path', $updatedPath, [Microsoft.Win32.RegistryValueKind]$kind)
        [Environment]::SetEnvironmentVariable('EHAR_PATH_REFRESH', $null, 'User')
    } else {
        $expanded = [Environment]::ExpandEnvironmentVariables($userPath)
        if (($expanded -split ';').TrimEnd('\') -notcontains $bin) {
            $updatedPath = (@($userPath, $bin) | Where-Object { $_ }) -join ';'
            $kind = if ($updatedPath.Contains('%')) { 'ExpandString' } else { 'String' }
            $environmentKey.SetValue('Path', $updatedPath, [Microsoft.Win32.RegistryValueKind]$kind)
            # Writing any user variable broadcasts the change to running programs.
            [Environment]::SetEnvironmentVariable('EHAR_PATH_REFRESH', $null, 'User')
        }
    }
}
finally { $environmentKey.Close() }
if ($prioritizeBin) {
    $sessionParts = @($env:Path -split ';' | Where-Object { $_ -and -not (Test-SameInstallDir $_ $bin) })
    $env:Path = (@($bin) + $sessionParts) -join ';'
} elseif (($env:Path -split ';').TrimEnd('\') -notcontains $bin) {
    $env:Path = "$bin;$env:Path"
}
[Environment]::SetEnvironmentVariable('EHAR_ROOT', $repo, 'User')
$env:EHAR_ROOT = $repo
if (-not $ShortcutOnly) {
    [Environment]::SetEnvironmentVariable('EHAR_NODE_HOME', $nodeHome, 'User')
    $env:EHAR_NODE_HOME = $nodeHome
}

Write-Host "Installed $launcher"
Write-Host 'Open PowerShell in your project folder and run ehar (Native Textual Cockpit), ehar --inline, or ehar gui.'
