# Builds AUTOQ as a standalone executable with embedded icon
param(
    [string]$Name = "AUTOQ",
    [string]$Entry = "main.py",
    [bool]$Debug = $false,
    [string]$OutputDir = $null,
    [bool]$UseSystemPython = $false,
    [bool]$SkipInstall = $false
)

# Resolve script directory robustly (handles synced paths, dot-sourcing, etc.)
$scriptPath = $MyInvocation.PSCommandPath
if (-not $scriptPath -or $scriptPath -eq '') {
    $scriptPath = $PSCommandPath
}
$scriptDir = Split-Path -Parent $scriptPath
if (-not $scriptDir -or $scriptDir -eq '') {
    $scriptDir = $PSScriptRoot
}
if (-not $scriptDir -or $scriptDir -eq '') {
    $scriptDir = Get-Location
}


# Set OutputDir to parent of scriptDir if not provided
if (-not $OutputDir -or $OutputDir -eq '') {
    $OutputDir = Split-Path -Parent $scriptDir
}
Write-Host "ScriptDir: $scriptDir"
Write-Host "OutputDir: $OutputDir"

# Simple UI: progress + status; logs only on error
Add-Type -AssemblyName System.Windows.Forms | Out-Null
Add-Type -AssemblyName System.Drawing | Out-Null
$form = New-Object System.Windows.Forms.Form
$form.Text = "AUTOQ Installer"
$form.StartPosition = 'CenterScreen'
$form.Size = New-Object System.Drawing.Size(520,160)
$form.FormBorderStyle = 'FixedDialog'
$form.MaximizeBox = $false
$form.MinimizeBox = $false
$status = New-Object System.Windows.Forms.Label
$status.AutoSize = $false
$status.TextAlign = 'MiddleLeft'
$status.Dock = 'Top'
$status.Height = 36
$status.Text = "Starte Installation..."
$progress = New-Object System.Windows.Forms.ProgressBar
$progress.Style = 'Marquee'
$progress.MarqueeAnimationSpeed = 25
$progress.Dock = 'Top'
$progress.Height = 22
$okBtn = New-Object System.Windows.Forms.Button
$okBtn.Text = "Schließen"
$okBtn.Enabled = $false
$okBtn.Dock = 'Bottom'
$okBtn.Add_Click({ $form.Close() })
$form.Controls.Add($okBtn)
$form.Controls.Add($progress)
$form.Controls.Add($status)
$form.Show()
$form.Refresh()
function Set-Status([string]$t){ $status.Text = $t; $form.Refresh() }
function Show-Error([string]$title,[string]$detail){
    $progress.Style='Blocks'; $progress.Value=0; $status.Text='Fehler';
    [System.Windows.Forms.MessageBox]::Show($detail,$title,[System.Windows.Forms.MessageBoxButtons]::OK,[System.Windows.Forms.MessageBoxIcon]::Error) | Out-Null
    $okBtn.Enabled = $true; $form.Refresh()
}
function Finish([string]$t){ $progress.Style='Blocks'; $progress.Value=100; $status.Text=$t; $okBtn.Enabled=$true; $form.Refresh() }
Set-Status "Pfad wird vorbereitet..."

# Guard: prompt to close running app before build
$distAppDir = Join-Path $OutputDir $Name
$targetExe = Join-Path $distAppDir ("{0}.exe" -f $Name)
try {
    # Detect running process with matching name and binary path
    $procs = Get-Process -Name $Name -ErrorAction SilentlyContinue
    $isRunningHere = $false
    foreach ($p in $procs) {
        try {
            $exePath = $p.MainModule.FileName
        } catch {
            $exePath = $null
        }
        if ($exePath -and (Test-Path $targetExe) -and ($exePath -ieq (Resolve-Path -Path $targetExe).Path)) {
            $isRunningHere = $true
            break
        }
    }
    if ($isRunningHere) {
        # Ask user whether to close the running app and continue
        Add-Type -AssemblyName System.Windows.Forms | Out-Null
        $msg = "'$Name.exe' is currently running from '$distAppDir'.Close the application now and continue the build?"
        $title = "Close $Name to Build"
        $result = [System.Windows.Forms.MessageBox]::Show($msg, $title, [System.Windows.Forms.MessageBoxButtons]::YesNo, [System.Windows.Forms.MessageBoxIcon]::Warning)
        if ($result -eq [System.Windows.Forms.DialogResult]::Yes) {
            foreach ($p in $procs) {
                try {
                    $p.CloseMainWindow() | Out-Null
                } catch {}
            }
            Start-Sleep -Seconds 2
            # Force kill remaining matching processes pointing to our target exe
            $procs = Get-Process -Name $Name -ErrorAction SilentlyContinue
            foreach ($p in $procs) {
                try {
                    $exePath = $null
                    try { $exePath = $p.MainModule.FileName } catch {}
                    if ($exePath -and (Test-Path $targetExe) -and ($exePath -ieq (Resolve-Path -Path $targetExe).Path)) {
                        Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
                    }
                } catch {}
            }
            # Wait up to 5 seconds for process to exit
            $deadline = (Get-Date).AddSeconds(5)
            do {
                $still = Get-Process -Name $Name -ErrorAction SilentlyContinue | Where-Object {
                    try {
                        $ep = $_.MainModule.FileName
                        return ($ep -and (Test-Path $targetExe) -and ($ep -ieq (Resolve-Path -Path $targetExe).Path))
                    } catch { return $false }
                }
                if (-not $still) { break }
                Start-Sleep -Milliseconds 250
            } while ((Get-Date) -lt $deadline)
            # Final check; abort if still running
            $stillRunning = Get-Process -Name $Name -ErrorAction SilentlyContinue | Where-Object {
                try {
                    $ep = $_.MainModule.FileName
                    return ($ep -and (Test-Path $targetExe) -and ($ep -ieq (Resolve-Path -Path $targetExe).Path))
                } catch { return $false }
            }
            if ($stillRunning) {
                [System.Windows.Forms.MessageBox]::Show("Could not close '$Name.exe'. Please close it manually and retry.", $title, [System.Windows.Forms.MessageBoxButtons]::OK, [System.Windows.Forms.MessageBoxIcon]::Error) | Out-Null
                exit 1
            }
        } else {
            Write-Host "Build aborted by user (application still running)."
            exit 1
        }
    }
} catch {
    Write-Warning "Process check failed, continuing build. $_"
}

# Optional: Check if dist folder appears locked by attempting a temp file write
try {
    if (Test-Path $distAppDir) {
        $tmp = Join-Path $distAppDir (".__build_lock_test_{0}.tmp" -f ([Guid]::NewGuid().ToString()))
        $fs = [System.IO.File]::Create($tmp)
        $fs.Close()
        Remove-Item -LiteralPath $tmp -Force -ErrorAction SilentlyContinue
    }
} catch {
    Show-Error "Zielordner gesperrt" "'$distAppDir' gesperrt. '$Name.exe' oder Explorer schließen und erneut versuchen. $_"
    exit 1
}

# Select Python 3.11 source: project venv preferred (default) or system launcher
if ($UseSystemPython) {
    $py311 = "py"
    $pyArgs = @("-3.11")
    Set-Status "System-Python (py -3.11) wird verwendet..."
} else {
    $py311 = Join-Path $scriptDir ".venv311\Scripts\python.exe"
    $pyArgs = @()
    Set-Status "Venv Python wird verwendet: $py311"
    if (-not (Test-Path $py311)) {
        Show-Error "Venv fehlt" "Python 3.11 venv nicht gefunden: $py311`nErstellen mit: py -3.11 -m venv .venv311"
        exit 1
    }
}

# Ensure PyInstaller is available (system or venv)
if (-not $SkipInstall) {
    $extraPackages = @("pyinstaller-hooks-contrib", "pandas", "openpyxl")
    if ($UseSystemPython) {
        & $py311 @pyArgs -m pip show pyinstaller > $null 2>&1
        if ($LASTEXITCODE -ne 0) {
            Set-Status "PyInstaller wird installiert (System)..."
            & $py311 @pyArgs -m pip install --user pyinstaller
        }
        foreach ($pkg in $extraPackages) {
            & $py311 @pyArgs -m pip show $pkg > $null 2>&1
            if ($LASTEXITCODE -ne 0) {
                Set-Status "Installiere $pkg (System)..."
                & $py311 @pyArgs -m pip install --user $pkg
            }
        }
    } else {
        & $py311 -m pip show pyinstaller > $null 2>&1
        if ($LASTEXITCODE -ne 0) {
            Set-Status "PyInstaller wird installiert (venv)..."
            & $py311 -m pip install pyinstaller
        }
        foreach ($pkg in $extraPackages) {
            & $py311 -m pip show $pkg > $null 2>&1
            if ($LASTEXITCODE -ne 0) {
                Set-Status "Installiere $pkg (venv)..."
                & $py311 -m pip install $pkg
            }
        }
    }
}

# Build args
$commonArgs = @(
    (Join-Path $scriptDir $Entry),
    "--name", $Name,
    "--noconfirm"
)


# Always include config.json from installer directory (scriptDir)
$dataArgs = @(
    "--add-data", ("{0};." -f (Join-Path $scriptDir "config.json")),
    "--add-data", ("{0};." -f (Join-Path $scriptDir "import_rules.json")),
    "--add-data", ("{0};." -f (Join-Path $scriptDir "AutoQ_ReadMe.md")),
    "--add-data", ("{0};tests" -f (Join-Path $scriptDir "tests\test-suite.py"))
)

if ($Debug) {
    # Console window + verbose import debugging
    $commonArgs += @("--console", "--debug", "imports", "--log-level", "DEBUG")
} else {
    # GUI app without console
    $commonArgs += @("--windowed")
}

# Build (onedir by default; add --onefile if desired) with custom dist path
Set-Status "Erzeuge EXE (PyInstaller)..."
if ($UseSystemPython) {
    & $py311 @pyArgs -m PyInstaller @commonArgs @dataArgs --distpath $OutputDir
} else {
    & $py311 -m PyInstaller @commonArgs @dataArgs --distpath $OutputDir
}
if ($LASTEXITCODE -ne 0) {
    Show-Error "PyInstaller Fehler" "PyInstaller beendete mit Code $LASTEXITCODE"
    exit $LASTEXITCODE
}

# List included Python modules (from the interpreter used for the build)
Set-Status "Module werden gelistet..."
try {
    if ($UseSystemPython) {
        & $py311 @pyArgs -m pip list
    } else {
        & $py311 -m pip list
    }
} catch {
    Write-Warning "Failed to list Python modules via pip. $_"
}

Finish "Installation abgeschlossen. EXE: $OutputDir\$Name\$Name.exe"
