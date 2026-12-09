# Native Windows installer for Punarnava (no WSL). From the project folder, double-click
# install.bat, or in PowerShell:
#   powershell -ExecutionPolicy Bypass -File .\install.ps1
# Safe to rerun: finished steps are skipped or quick.
#   -SkipOCR        don't install IndicOCR now
#   -SkipLatex      don't install TinyTeX/LuaLaTeX (the print PDF then uses Typst)
#   -SkipProofread  don't download the optional Gemma 4 proofreader (~4.3 GB)
#   -SkipShortcut   don't create the Desktop / Start menu shortcuts
param([switch]$SkipOCR, [switch]$SkipLatex, [switch]$SkipProofread, [switch]$SkipShortcut)

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'
$env:HF_HUB_DISABLE_SYMLINKS_WARNING = '1'

function Step($msg) { Write-Host "`n== $msg" -ForegroundColor Cyan }
function Run {
    # Plain $args (no param block) so arguments like -m or -q are passed through untouched.
    $exe, $rest = $args
    & $exe @rest
    if ($LASTEXITCODE -ne 0) { throw "Failed ($LASTEXITCODE): $exe $($rest -join ' ')" }
}

# ---------------------------------------------------------------- 1. Python
Step '1/8 Python 3.10-3.13'
function Find-Python {
    foreach ($c in @(@('py', '-3.12'), @('py', '-3.11'), @('py', '-3.13'), @('python'), @('python3'))) {
        if (-not (Get-Command $c[0] -ErrorAction SilentlyContinue)) { continue }
        $args_ = @($c | Select-Object -Skip 1)
        try { $v = & $c[0] @args_ -c 'import sys; print(sys.version_info[0] * 100 + sys.version_info[1])' 2>$null } catch { continue }
        if ($LASTEXITCODE -eq 0 -and "$v" -match '^3(1[0-3])$') { return , $c }
    }
    return $null
}
$py = Find-Python
if (-not $py) {
    Write-Host 'No suitable Python found. Installing Python 3.12 for your user with winget...'
    Run winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
    $env:Path = [Environment]::GetEnvironmentVariable('Path', 'User') + ';' + $env:Path
    $py = Find-Python
    if (-not $py) { throw 'Python installed but not found. Open a new PowerShell window and rerun install.ps1.' }
}
$pyArgs = @($py | Select-Object -Skip 1)
Write-Host "Using: $($py -join ' ')"

# ---------------------------------------------------------------- 2. venv + packages
Step '2/8 Python environment (.venv) with CPU-only PyTorch'
$vpy = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path $vpy)) { Run $py[0] @pyArgs -m venv .venv }
Run $vpy -m pip install -q --upgrade pip
Run $vpy -m pip install -q torch torchvision --index-url https://download.pytorch.org/whl/cpu
Run $vpy -m pip install -q -r requirements.txt

# ---------------------------------------------------------------- 3. word lists + dictionaries
Step '3/8 Word lists + dictionaries (Hunspell, Subtitles, C.P. Brown, Janapada, Wiktionary)'
& $vpy scripts\fetch_wordlists.py
if ($LASTEXITCODE -ne 0) { Write-Warning 'Some downloads failed. Rerun install.ps1 later; the app still works without them.' }

# ---------------------------------------------------------------- 4. tests
Step '4/8 Tests'
& $vpy -m pytest -q
if ($LASTEXITCODE -ne 0) { Write-Warning 'Some tests failed: see above. Send the output to Claude.' }

# ---------------------------------------------------------------- 5. IndicOCR
Step '5/8 IndicOCR for CPU (~1.1 GB once; no login needed)'
if ($SkipOCR) {
    Write-Host 'Skipped (-SkipOCR). Later: .venv\Scripts\python.exe scripts\setup_indicocr.py'
} else {
    & $vpy scripts\setup_indicocr.py
    if ($LASTEXITCODE -ne 0) { Write-Warning 'IndicOCR setup failed: see the error above. Rerun install.bat to retry (downloads resume).' }
    # Original (official) weights: the default when present. Needs Hugging Face access (SETUP.md).
    if ($env:HF_TOKEN -or (Test-Path (Join-Path $env:USERPROFILE '.cache\huggingface\token'))) {
        Write-Host '  Original IndicOCR weights (~1.9 GB once) ...'
        & $vpy -c "from huggingface_hub import snapshot_download as d; print('  ' + d('bodhan-ai/indic-ocr'))"
        if ($LASTEXITCODE -ne 0) { Write-Warning 'Original weights not downloaded (no access yet?). OCR will use the 8-bit model.' }
    } else {
        Write-Host '  Not logged in to Hugging Face: OCR will use the 8-bit model. For the original weights see SETUP.md.'
    }
}

# ---------------------------------------------------------------- 6. LuaLaTeX
Step '6/8 LuaLaTeX for the 6x9 print PDF (TinyTeX, ~75 MB once; offline afterwards)'
if ($SkipLatex) {
    Write-Host 'Skipped (-SkipLatex). The PDF will be made with Typst. Later: .venv\Scripts\python.exe scripts\setup_latex.py'
} else {
    & $vpy scripts\setup_latex.py
    if ($LASTEXITCODE -ne 0) { Write-Warning 'TinyTeX setup failed: the PDF will be made with Typst. Rerun install.bat to retry.' }
}

# ---------------------------------------------------------------- 7. proofreader
Step '7/8 Optional proofreader: Gemma 4 E2B (~4.3 GB once, no login; off until you switch it on)'
if ($SkipProofread -or $SkipOCR) {
    Write-Host 'Skipped. Later: .venv\Scripts\python.exe scripts\setup_proofread.py'
} else {
    & $vpy scripts\setup_proofread.py
    if ($LASTEXITCODE -ne 0) { Write-Warning 'Proofreader download failed; everything else works. Rerun install.bat to retry.' }
}

# ---------------------------------------------------------------- 8. shortcuts
Step '8/8 Shortcuts'
if ($SkipShortcut) {
    Write-Host 'Skipped (-SkipShortcut).'
} else {
    $shell = New-Object -ComObject WScript.Shell
    $targets = @(
        [Environment]::GetFolderPath('Desktop'),
        (Join-Path ([Environment]::GetFolderPath('Programs')) '')
    )
    foreach ($dir in $targets) {
        $lnk = $shell.CreateShortcut((Join-Path $dir 'Punarnava.lnk'))
        $lnk.TargetPath = Join-Path $PSScriptRoot '.venv\Scripts\pythonw.exe'
        $lnk.Arguments = '-m punarnava.app'
        $lnk.WorkingDirectory = $PSScriptRoot
        $lnk.Description = 'Punarnava - Telugu book digitizer'
        $ico = Join-Path $PSScriptRoot 'scripts\punarnava.ico'
        if (Test-Path $ico) { $lnk.IconLocation = $ico }
        $lnk.Save()
        Write-Host "  $($lnk.FullName)"
    }
}

Write-Host "`nDone. Start Punarnava from the Desktop / Start menu shortcut, or:  .\scripts\Punarnava.bat" -ForegroundColor Green
Write-Host 'Your books and word list live in ' -NoNewline; Write-Host (Join-Path $env:USERPROFILE 'Punarnava') -NoNewline -ForegroundColor White; Write-Host ' (back this folder up).'
