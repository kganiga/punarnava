# Native Windows installer for Punarnava (no WSL). From the project folder, double-click
# install.bat, or in PowerShell:
#   powershell -ExecutionPolicy Bypass -File .\install.ps1
# Safe to rerun: finished steps are skipped or quick.
#   -SkipOCR        don't install IndicOCR now
#   -SkipLatex      don't install TinyTeX/LuaLaTeX (the print PDF then uses Typst)
#   -SkipProofread  don't download the optional Gemma 4 proofreader (~4.3 GB)
#   -SkipShortcut   don't create the Desktop / Start menu shortcuts
#   -ModelsFrom D:\copy   take the original IndicOCR weights from a folder instead of downloading
#   -SkipTests      don't run the test suite (the shared setup .exe passes this)
#   -NoToken        never ask for a Hugging Face token: use the 8-bit model (the shared setup .exe passes this)
# Original IndicOCR weights: the installer asks for a Hugging Face read token if it needs one (or
# reads hf_token.txt next to install.bat), or takes a copy of the model folder from .\indic-ocr-original\
# or -ModelsFrom (see SETUP.md). Without either, the 8-bit model is used.
param([switch]$SkipOCR, [switch]$SkipLatex, [switch]$SkipProofread, [switch]$SkipShortcut, [string]$ModelsFrom = '',
      [switch]$SkipTests, [switch]$NoToken)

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
    $own = Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe'   # where python.org's installer puts it
    foreach ($c in @(@('py', '-3.12'), @('py', '-3.11'), @('py', '-3.13'), @('python'), @('python3'), @($own))) {
        if (-not (Get-Command $c[0] -ErrorAction SilentlyContinue)) { continue }
        $args_ = @($c | Select-Object -Skip 1)
        try { $v = & $c[0] @args_ -c 'import sys; print(sys.version_info[0] * 100 + sys.version_info[1])' 2>$null } catch { continue }
        if ($LASTEXITCODE -eq 0 -and "$v" -match '^3(1[0-3])$') { return , $c }
    }
    return $null
}
$py = Find-Python
if (-not $py) {
    Write-Host 'No suitable Python found. Installing Python 3.12 for your user (no admin needed)...'
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        & winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
        $env:Path = [Environment]::GetEnvironmentVariable('Path', 'User') + ';' + $env:Path
        $py = Find-Python
    }
    if (-not $py) {
        # No winget (or it failed): python.org's own installer, checked by its Python Software Foundation signature
        $url = 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe'
        $exe = Join-Path $env:TEMP 'python-3.12.10-amd64.exe'
        Write-Host "  Downloading $url"
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        Invoke-WebRequest -Uri $url -OutFile $exe -UseBasicParsing
        $sig = Get-AuthenticodeSignature $exe
        if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notmatch 'Python Software Foundation') { Remove-Item $exe; throw 'The Python download is not signed by python.org: run setup again.' }
        $p = Start-Process $exe -ArgumentList '/quiet', 'InstallAllUsers=0', 'PrependPath=1', 'Include_launcher=1', 'Include_test=0' -Wait -PassThru
        Remove-Item $exe -ErrorAction SilentlyContinue
        if ($p.ExitCode -ne 0) { throw "Python setup failed ($($p.ExitCode))." }
        $env:Path = [Environment]::GetEnvironmentVariable('Path', 'User') + ';' + $env:Path
        $py = Find-Python
    }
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
if ($SkipTests) { Write-Host 'Skipped.' } else {
    & $vpy -m pytest -q
    if ($LASTEXITCODE -ne 0) { Write-Warning 'Some tests failed: see above. Send the output to Claude.' }
}

# ---------------------------------------------------------------- 5. IndicOCR
Step '5/8 IndicOCR: 8-bit build (~1.1 GB) + original weights (~1.9 GB), no login on this PC'
if ($SkipOCR) {
    Write-Host 'Skipped (-SkipOCR). Later: .venv\Scripts\python.exe scripts\setup_indicocr.py'
} else {
    & $vpy scripts\setup_indicocr.py
    if ($LASTEXITCODE -ne 0) { Write-Warning 'IndicOCR setup failed: see the error above. Rerun install.bat to retry (downloads resume).' }
    # Original (official) weights: the default when present. No Hugging Face login on this
    # computer: copied from -ModelsFrom / an 'indic-ocr-original' folder / this PC's HF cache, or
    # downloaded with the read token in hf_token.txt. Every file is checked against the official hashes.
    Write-Host '  Original IndicOCR weights (~1.9 GB once) ...'
    $origArgs = @()
    if ($ModelsFrom) { $origArgs = @('--from', $ModelsFrom) }
    & $vpy scripts\setup_original.py @origArgs
    $tries = 0
    while (($LASTEXITCODE -eq 3 -or $LASTEXITCODE -eq 4) -and $tries -lt 3 -and -not $NoToken) {
        $tries++
        Write-Host ''
        Write-Host '  The original IndicOCR model needs a free Hugging Face read token (asked once; never saved).' -ForegroundColor Yellow
        Write-Host '   1. Sign in at https://huggingface.co and accept the conditions at'
        Write-Host '      https://huggingface.co/bodhan-ai/indic-ocr  (short form, approved at once)'
        Write-Host '   2. Make a token at https://huggingface.co/settings/tokens'
        Write-Host '      (type "Read", or fine-grained with read access to bodhan-ai/indic-ocr)'
        Write-Host '   3. Paste it below. Press Enter with nothing to skip: the 8-bit model works without it.'
        $sec = Read-Host '  Token' -AsSecureString
        $tok = [Runtime.InteropServices.Marshal]::PtrToStringBSTR([Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec)).Trim()
        if (-not $tok) { Write-Host '  Skipped.'; break }
        $env:HF_TOKEN = $tok
        & $vpy scripts\setup_original.py @origArgs
        Remove-Item Env:HF_TOKEN -ErrorAction SilentlyContinue
        $tok = $null
    }
    if ($LASTEXITCODE -ne 0) { Write-Warning 'Original weights not installed. OCR will use the 8-bit model; rerun install.bat any time to add them (downloads resume).' }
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
    # The shortcut carries the same AppUserModelID the app sets on itself (punarnava/app/main.py),
    # so Windows shows the running window as "Punarnava" with its icon, not as Python.
    $appIdCode = @'
using System;
using System.Runtime.InteropServices;
public static class PunarnavaLnk {
    [StructLayout(LayoutKind.Sequential, Pack = 4)]
    public struct PropertyKey { public Guid fmtid; public uint pid; }
    [StructLayout(LayoutKind.Explicit, Size = 24)]
    public struct PropVariant { [FieldOffset(0)] public ushort vt; [FieldOffset(8)] public IntPtr p; }
    [ComImport, Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IPropertyStore {
        void GetCount(out uint c); void GetAt(uint i, out PropertyKey k);
        void GetValue(ref PropertyKey k, out PropVariant v); void SetValue(ref PropertyKey k, ref PropVariant v);
        void Commit();
    }
    [DllImport("shell32.dll", CharSet = CharSet.Unicode, PreserveSig = false)]
    static extern void SHGetPropertyStoreFromParsingName(string path, IntPtr bc, int flags, ref Guid iid,
        [MarshalAs(UnmanagedType.Interface)] out IPropertyStore store);
    public static void SetAppId(string lnk, string appId) {
        Guid iid = new Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99");
        IPropertyStore store;
        SHGetPropertyStoreFromParsingName(lnk, IntPtr.Zero, 2 /* GPS_READWRITE */, ref iid, out store);
        PropertyKey key = new PropertyKey { fmtid = new Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"), pid = 5 };
        PropVariant v = new PropVariant { vt = 31 /* VT_LPWSTR */, p = Marshal.StringToCoTaskMemUni(appId) };
        try { store.SetValue(ref key, ref v); store.Commit(); }
        finally { Marshal.FreeCoTaskMem(v.p); Marshal.ReleaseComObject(store); }
    }
}
'@
    try { Add-Type -TypeDefinition $appIdCode -ErrorAction Stop } catch { Write-Warning "Taskbar identity helper not available: $_" }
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
        try { [PunarnavaLnk]::SetAppId($lnk.FullName, 'Punarnava.Desktop') }
        catch { Write-Warning "Shortcut works, but Windows may group the window under Python: $_" }
        Write-Host "  $($lnk.FullName)"
    }
}

Write-Host "`nDone. Start Punarnava from the Desktop / Start menu shortcut, or:  .\scripts\Punarnava.bat" -ForegroundColor Green
Write-Host 'Your books and word list live in ' -NoNewline; Write-Host (Join-Path $env:USERPROFILE 'Punarnava') -NoNewline -ForegroundColor White; Write-Host ' (back this folder up).'
