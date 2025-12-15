# Converts build_autoq.ps1 into a standalone EXE using ps2exe
Write-Host "Creating installer EXE from build_autoq.ps1..."

# Ensure ps2exe is available
if (-not (Get-Module -ListAvailable -Name ps2exe)) {
    Write-Host "ps2exe module not found. Installing for current user..."
    try {
        Install-Module ps2exe -Scope CurrentUser -Force -ErrorAction Stop
    } catch {
        Write-Error "Failed to install ps2exe. $_"
        exit 1
    }
}
Import-Module ps2exe -ErrorAction Stop

# Resolve paths robustly
$scriptRoot = $PSScriptRoot
if (-not $scriptRoot) { $scriptRoot = Split-Path -Parent $MyInvocation.PSCommandPath }
if (-not $scriptRoot) { $scriptRoot = Get-Location }

$inputPath = Join-Path $scriptRoot "build_autoq.ps1"
if (-not (Test-Path -LiteralPath $inputPath)) {
    Write-Error "Source script not found: $inputPath"
    exit 1
}

$outFile = Join-Path $scriptRoot "AutoQ_installer.exe"

# Convert
$noConsole = $false
$title = "AUTOQ Installer"
# Use no icon by default to avoid resource errors. Provide a .ico manually if desired.
$icon = $null
Write-Host "Converting '$inputPath' -> '$outFile' (NoConsole=$noConsole)" -ForegroundColor Cyan
try {
    if ($icon) {
        Invoke-ps2exe -InputFile $inputPath -OutputFile $outFile -Title $title -IconFile $icon -NoConsole:$noConsole -Verbose
    } else {
        Invoke-ps2exe -InputFile $inputPath -OutputFile $outFile -Title $title -NoConsole:$noConsole -Verbose
    }
} catch {
    Write-Error "Conversion failed. $_"
    exit 1
}

# Validate success: command status and output file existence with non-zero size
$success = $?
if (-not $success) {
    Write-Error "Conversion reported failure."
    exit 1
}
if (-not (Test-Path -LiteralPath $outFile)) {
    Write-Error "Conversion did not produce the output file: $outFile"
    exit 1
}
try {
    $fi = Get-Item -LiteralPath $outFile
    if ($fi.Length -le 0) {
        Write-Error "Output file has zero length: $outFile"
        exit 1
    }
} catch {
    Write-Error "Could not verify output file size: $outFile. $_"
    exit 1
}

Write-Host "Done. EXE created at: $outFile" -ForegroundColor Green
