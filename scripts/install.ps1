[CmdletBinding()]
param(
    [string]$CommandName = 'ehar'
)

$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$bin = Join-Path $env:LOCALAPPDATA 'EnforcerHarness\bin'
$legacyV3Dir = Join-Path $env:LOCALAPPDATA 'EnforcerHarnessV3'
$legacyV3Bin = Join-Path $legacyV3Dir 'bin'
$launcher = Join-Path $bin ($CommandName + '.exe')
$compiler = Join-Path ([Runtime.InteropServices.RuntimeEnvironment]::GetRuntimeDirectory()) 'csc.exe'

if (-not (Test-Path -LiteralPath $compiler)) {
    $compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
}
if (-not (Test-Path -LiteralPath $compiler)) {
    throw 'The Windows .NET Framework 4 compiler (csc.exe) is required to build ehar.exe.'
}

Write-Host "Syncing unified Python environment in $repo..." -ForegroundColor Cyan
Push-Location $repo
try {
    & uv sync --extra dev
    if ($LASTEXITCODE -ne 0) { throw 'uv sync failed.' }
} finally {
    Pop-Location
}

$opa = Join-Path $repo '.tools\opa.exe'
if (Test-Path -LiteralPath $opa) {
    Write-Host "Verified pinned OPA: $opa" -ForegroundColor Green
} else {
    Write-Warning "OPA binary not found at $opa. Pure-Python deterministic gate evaluation will be used as fallback."
}

$lanes = @('agy', 'grok', 'claude', 'codex') | Where-Object { Get-Command $_ -ErrorAction SilentlyContinue }
if ($lanes) {
    Write-Host "Subscription CLIs found: $($lanes -join ', '). Each uses its own login (zero API keys)."
} else {
    Write-Warning 'Install and sign in to at least one subscription CLI (agy, grok, claude, or codex).'
}

New-Item -ItemType Directory -Path $bin -Force | Out-Null
$pending = Join-Path $bin ('ehar-' + [guid]::NewGuid().ToString('N') + '.exe')
$backup = "$pending.previous"
try {
    & $compiler /nologo /target:exe /optimize+ "/out:$pending" (Join-Path $repo 'launcher\Program.cs')
    if ($LASTEXITCODE -ne 0) { throw 'ehar.exe compilation failed.' }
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
    foreach ($previous in Get-ChildItem -LiteralPath $bin -File -Filter 'ehar-*.exe.previous' -ErrorAction SilentlyContinue) {
        if ($previous.Name -match '^ehar-[0-9a-f]{32}\.exe\.previous$') {
            try { Remove-Item -LiteralPath $previous.FullName -ErrorAction Stop } catch {}
        }
    }
}

function Test-SameInstallDir([string]$Entry, [string]$Target) {
    if ([string]::IsNullOrWhiteSpace($Entry)) { return $false }
    $left = [Environment]::ExpandEnvironmentVariables($Entry).TrimEnd('\', '/')
    $right = $Target.TrimEnd('\', '/')
    return [string]::Equals($left, $right, [StringComparison]::OrdinalIgnoreCase)
}

# Update User PATH: prioritize EnforcerHarness\bin and remove legacy EnforcerHarnessV3\bin
$environmentKey = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey('Environment', $true)
try {
    $userPath = [string]$environmentKey.GetValue('Path', '', [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames)
    $parts = @()
    if ($userPath) { $parts = @($userPath -split ';' | Where-Object { $_ -ne '' }) }
    $kept = New-Object System.Collections.Generic.List[string]
    foreach ($entry in $parts) {
        if (Test-SameInstallDir $entry $bin) { continue }
        if (Test-SameInstallDir $entry $legacyV3Bin) { continue }
        [void]$kept.Add($entry)
    }
    $updatedParts = New-Object System.Collections.Generic.List[string]
    [void]$updatedParts.Add($bin)
    foreach ($entry in $kept) { [void]$updatedParts.Add($entry) }
    $updatedPath = [string]::Join(';', $updatedParts.ToArray())
    $kind = if ($updatedPath.Contains('%')) { 'ExpandString' } else { 'String' }
    $environmentKey.SetValue('Path', $updatedPath, [Microsoft.Win32.RegistryValueKind]$kind)
    [Environment]::SetEnvironmentVariable('EHAR_PATH_REFRESH', $null, 'User')
} finally {
    $environmentKey.Close()
}

$sessionParts = @($env:Path -split ';' | Where-Object { $_ -and -not (Test-SameInstallDir $_ $bin) -and -not (Test-SameInstallDir $_ $legacyV3Bin) })
$env:Path = (@($bin) + $sessionParts) -join ';'
[Environment]::SetEnvironmentVariable('EHAR_ROOT', $repo, 'User')
$env:EHAR_ROOT = $repo

# Remove legacy EnforcerHarnessV3 AppData dir if present
if (Test-Path -LiteralPath $legacyV3Dir) {
    Remove-Item -LiteralPath $legacyV3Dir -Recurse -Force -ErrorAction SilentlyContinue
    Write-Host "Removed legacy $legacyV3Dir" -ForegroundColor Yellow
}

# Update ~/.gemini/config/mcp_config.json to point `eh` at unified harness (preserving other servers)
$mcpConfigPath = Join-Path $env:USERPROFILE '.gemini\config\mcp_config.json'
$venvPy = Join-Path $repo '.venv\Scripts\python.exe'
$mcpDir = Split-Path -Parent $mcpConfigPath
New-Item -ItemType Directory -Path $mcpDir -Force | Out-Null
$pyUpdate = @"
import json
from pathlib import Path
p = Path(r'''$mcpConfigPath''')
data = {}
if p.is_file():
    try:
        loaded = json.loads(p.read_text(encoding='utf-8'))
        if isinstance(loaded, dict):
            data = loaded
    except Exception:
        data = {}
servers = data.setdefault('mcpServers', {})
if not isinstance(servers, dict):
    servers = {}
    data['mcpServers'] = servers
servers['eh'] = {
    'command': r'''$venvPy''',
    'args': ['-u', '-m', 'enforcer.mcp_entry', '--stdio'],
    'disabled': False,
}
p.write_text(json.dumps(data, indent=2) + '\n', encoding='utf-8')
print('Updated MCP config:', p)
"@
& $venvPy -c $pyUpdate

Write-Host "Installed unified launcher: $launcher" -ForegroundColor Green
Write-Host "Run 'ehar' (Native TUI), 'ehar --inline' (Rich REPL), or 'ehar gui' (Browser Cockpit) from any project folder." -ForegroundColor Green
