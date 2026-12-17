# Punarnava setup, run from inside Punarnava-Setup.exe (made by scripts/build_setup.ps1).
# Copies the app into %LOCALAPPDATA%\Programs\Punarnava, then runs its install.ps1, which installs
# Python if it is missing, the app's packages, the 8-bit OCR model, the dictionaries and shortcuts.
# Rerun it to update: books in %USERPROFILE%\Punarnava and downloaded models are kept.
param([string]$Dest = (Join-Path $env:LOCALAPPDATA 'Programs\Punarnava'), [switch]$SkipShortcut, [switch]$Yes)
$ErrorActionPreference = 'Stop'
$Host.UI.RawUI.WindowTitle = 'Punarnava setup'
Write-Host ''
Write-Host '  Punarnava : Telugu book digitizer' -ForegroundColor Cyan
Write-Host '  Everything runs on this computer; nothing is sent anywhere after setup.'
Write-Host ''
Write-Host "  It will be installed in $Dest"
Write-Host '  Setup downloads about 2.5 GB (Python if needed, the OCR model, dictionaries)'
Write-Host '  and takes 15 to 40 minutes depending on your internet. Keep this window open.'
Write-Host ''
$args_ = @('-SkipTests', '-NoToken')
if ($SkipShortcut) { $args_ += '-SkipShortcut' }
$proof = if ($Yes) { 'n' } else { Read-Host '  Also download the optional proofreader (4.3 GB more, slower reading, fewer mistakes)? [y/N]' }
if ($proof -notmatch '^[yY]') { $args_ += '-SkipProofread' }

try {
    New-Item -ItemType Directory -Force $Dest | Out-Null
    Write-Host "`n== Copying the app"
    Expand-Archive -Path (Join-Path $PSScriptRoot 'punarnava.zip') -DestinationPath $Dest -Force
    & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Dest 'install.ps1') @args_
    if ($LASTEXITCODE -ne 0) { throw "install.ps1 stopped ($LASTEXITCODE)" }
    Write-Host "`nAll done. Open Punarnava from the Desktop or the Start menu." -ForegroundColor Green
} catch {
    Write-Host "`nSetup did not finish: $_" -ForegroundColor Red
    Write-Host 'Run Punarnava-Setup.exe again: finished steps are skipped and downloads resume.'
}
if (-not $Yes) { Read-Host "`nPress Enter to close" | Out-Null }
