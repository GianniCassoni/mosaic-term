<#
.SYNOPSIS
    EXPERIMENTAL: Install mosaic-term into WSL 2 (Ubuntu) on Windows 11 with WSLg.

.DESCRIPTION
    Checks Windows version, WSL 2 status, and the Ubuntu distribution. If anything
    is missing, prints the exact Administrator commands to run instead of running
    them itself. Never changes ExecutionPolicy and never touches any WSL
    distribution other than Ubuntu.
#>
[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function ConvertFrom-WslText {
    param(
        [Parameter(ValueFromPipeline = $true)]
        $InputObject
    )
    process {
        if ($null -eq $InputObject) {
            return
        }
        $clean = ([string]$InputObject) -replace "`0", '' -replace "^\uFEFF", ''
        $clean = $clean.Trim()
        if ($clean.Length -gt 0) {
            $clean
        }
    }
}

function Invoke-WslQuery {
    param(
        [Parameter(Mandatory = $true)]
        [string[]]$Arguments
    )
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $output = @()
    $exitCode = 1
    try {
        $raw = & wsl.exe @Arguments 2>&1
        $exitCode = $LASTEXITCODE
        $output = @($raw | ConvertFrom-WslText)
    }
    catch {
        $exitCode = 1
        $output = @()
    }
    finally {
        $ErrorActionPreference = $prevEap
    }
    return [PSCustomObject]@{
        ExitCode = $exitCode
        Lines    = $output
    }
}

Write-Host 'Note: Windows support for mosaic-term is EXPERIMENTAL (runs Linux Mosaic via WSL 2 / WSLg).'
Write-Host ''

# ------------------------------------------------------- Windows build check --
$osBuild = [System.Environment]::OSVersion.Version.Build
if ($osBuild -lt 22000) {
    Write-Warning "Detected Windows build $osBuild (older than Windows 11 build 22000). WSLg GUI support may be missing or limited."
}

# --------------------------------------------------------- WSL 2 / Ubuntu check --
$wslCmd = Get-Command wsl.exe -ErrorAction SilentlyContinue
if ($null -eq $wslCmd) {
    Write-Error 'wsl.exe was not found on this system.' -ErrorAction Continue
    Write-Host ''
    Write-Host 'Open PowerShell as Administrator and run:'
    Write-Host '  wsl --install -d Ubuntu'
    Write-Host 'Then reboot Windows, launch Ubuntu once from the Start menu to create a Linux user, and re-run this script.'
    exit 1
}

$status = Invoke-WslQuery -Arguments @('--status')
if ($status.ExitCode -ne 0) {
    Write-Error 'WSL 2 does not appear to be installed or ready.' -ErrorAction Continue
    Write-Host ''
    Write-Host 'Open PowerShell as Administrator and run:'
    Write-Host '  wsl --install -d Ubuntu'
    Write-Host 'Then reboot Windows, launch Ubuntu once from the Start menu to create a Linux user, and re-run this script.'
    exit 1
}

$statusText = $status.Lines -join "`n"
if ($statusText -match 'Default Version\s*:\s*1\b') {
    Write-Warning 'WSL default version appears to be 1. WSL 2 with WSLg is required for Mosaic GUI windows.'
    Write-Host 'To switch the default version, run in an Administrator PowerShell:'
    Write-Host '  wsl --set-default-version 2'
    Write-Host ''
}

$distroQuery = Invoke-WslQuery -Arguments @('-l', '-q')
if ($distroQuery.ExitCode -ne 0) {
    Write-Error 'Unable to list installed WSL distributions.' -ErrorAction Continue
    Write-Host ''
    Write-Host 'Open PowerShell as Administrator and run:'
    Write-Host '  wsl --install -d Ubuntu'
    Write-Host 'Then reboot Windows, launch Ubuntu once from the Start menu to create a Linux user, and re-run this script.'
    exit 1
}

$hasUbuntu = $false
foreach ($line in $distroQuery.Lines) {
    if ($line -ieq 'Ubuntu') {
        $hasUbuntu = $true
        break
    }
}

if (-not $hasUbuntu) {
    Write-Error 'The WSL "Ubuntu" distribution is not installed.' -ErrorAction Continue
    Write-Host ''
    Write-Host 'Open PowerShell as Administrator and run:'
    Write-Host '  wsl --install -d Ubuntu'
    Write-Host 'Then reboot Windows, launch Ubuntu once from the Start menu to create a Linux user, and re-run this script.'
    exit 1
}

# ---------------------------------------------------- resolve repo & install --
$winRepo = $PSScriptRoot
if ([string]::IsNullOrWhiteSpace($winRepo)) {
    Write-Error 'Could not determine script directory ($PSScriptRoot is empty).' -ErrorAction Continue
    exit 1
}

$winInstallScript = Join-Path $winRepo 'install.sh'
if (-not (Test-Path -LiteralPath $winInstallScript -PathType Leaf)) {
    Write-Error "Missing install.sh next to this script: $winInstallScript" -ErrorAction Continue
    exit 1
}

# Pass the Windows path directly via --exec (no Linux shell parsing of \, spaces, $, etc.).
$wslPathQuery = Invoke-WslQuery -Arguments @('-d', 'Ubuntu', '--exec', 'wslpath', '-u', $winRepo)
if ($wslPathQuery.ExitCode -ne 0 -or $wslPathQuery.Lines.Count -eq 0) {
    Write-Error "Failed to convert Windows path to a WSL path using Ubuntu: $winRepo" -ErrorAction Continue
    Write-Host 'Make sure you have opened Ubuntu at least once to finish initial setup, then try again.'
    exit 1
}

$wslRepo = $wslPathQuery.Lines[0]
$wslInstallScript = "$wslRepo/install.sh"

Write-Host "Running Mosaic installer inside WSL Ubuntu: $wslInstallScript"
Write-Host ''

# Start in Linux home (~) and invoke /bin/bash directly via --exec (no outer shell parsing).
& wsl.exe -d Ubuntu --cd ~ --exec /bin/bash -- $wslInstallScript
$installExit = $LASTEXITCODE
if ($installExit -ne 0) {
    Write-Error "WSL installer exited with code $installExit." -ErrorAction Continue
    exit $installExit
}

# -------------------------------------------------------- Start menu shortcut --
if ([string]::IsNullOrWhiteSpace($env:APPDATA)) {
    Write-Warning 'APPDATA is not set; skipping Start menu shortcut creation.'
}
else {
    $programsDir = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs'
    $shortcutPath = Join-Path $programsDir 'Mosaic.lnk'
    $shell = $null
    $shortcut = $null
    try {
        if (-not (Test-Path -LiteralPath $programsDir -PathType Container)) {
            New-Item -ItemType Directory -Path $programsDir -Force | Out-Null
        }
        $shell = New-Object -ComObject WScript.Shell
        $shortcut = $shell.CreateShortcut($shortcutPath)
        $shortcut.TargetPath = $wslCmd.Source
        # Start in Linux home (~), bypass outer shell (--exec), and use double quotes
        # for Windows CreateProcess/CommandLineToArgvW (single quotes are not delimiters).
        $shortcut.Arguments = '-d Ubuntu --cd ~ --exec /bin/bash -lc "exec \"$HOME/.local/bin/mosaic-term\""'
        $shortcut.WindowStyle = 7
        $shortcut.Description = 'Mosaic - Tiled terminal grid for AI coding agents (experimental WSL 2 / WSLg)'
        $shortcut.Save()
        Write-Host "installed: $shortcutPath"
    }
    catch {
        Write-Warning "Could not create Start menu shortcut at ${shortcutPath}: $($_.Exception.Message)"
    }
    finally {
        if ($null -ne $shortcut) {
            [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($shortcut)
        }
        if ($null -ne $shell) {
            [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($shell)
        }
    }
}

Write-Host ''
Write-Host 'mosaic-term (experimental Windows / WSL 2) installation complete.'
Write-Host ''
Write-Host 'Important notes:'
Write-Host '  1. Windows support is EXPERIMENTAL (runs Linux Mosaic inside WSL 2 / WSLg).'
Write-Host '  2. Keep your projects inside the Linux filesystem (~/..., not /mnt/c/...) for speed and permissions.'
Write-Host '  3. Install AI coding agents (claude, codex, agy) inside WSL Ubuntu.'
