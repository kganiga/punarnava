# Makes dist\Punarnava-Setup.exe, a one-file setup to give to someone else.
# It holds the app's code as last committed (not the copyrighted test page, models, books or
# .venv); the setup downloads Python (if needed), the model and dictionaries on the other PC.
# Uses IExpress, which comes with Windows.   powershell -ExecutionPolicy Bypass -File scripts\build_setup.ps1
param([string]$Ref = 'HEAD')
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$work = Join-Path $root 'dist\setup-build'
Remove-Item -Recurse -Force $work -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force $work | Out-Null
$zip = Join-Path $work 'punarnava.zip'
git -C $root archive --format=zip -o $zip $Ref -- . ':!tests/real_page' ':!tests/test_real_page.py' ':!scripts/eval_real_page.py' ':!installer'
if ($LASTEXITCODE -ne 0) { throw 'git archive failed' }
Copy-Item (Join-Path $root 'installer\setup.ps1'), (Join-Path $root 'installer\setup.cmd') $work
$out = Join-Path $root 'dist\Punarnava-Setup.exe'
$sed = @"
[Version]
Class=IEXPRESS
SEDVersion=3
[Options]
PackagePurpose=InstallApp
ShowInstallProgramWindow=0
HideExtractAnimation=1
UseLongFileName=1
InsideCompressed=0
CAB_FixedSize=0
CAB_ResvCodeSigning=0
RebootMode=N
InstallPrompt=%InstallPrompt%
DisplayLicense=%DisplayLicense%
FinishMessage=%FinishMessage%
TargetName=%TargetName%
FriendlyName=%FriendlyName%
AppLaunched=%AppLaunched%
PostInstallCmd=%PostInstallCmd%
AdminQuietInstCmd=%AdminQuietInstCmd%
UserQuietInstCmd=%UserQuietInstCmd%
SourceFiles=SourceFiles
[Strings]
InstallPrompt=
DisplayLicense=
FinishMessage=
TargetName=$out
FriendlyName=Punarnava setup
AppLaunched=cmd /c setup.cmd
PostInstallCmd=<None>
AdminQuietInstCmd=
UserQuietInstCmd=
FILE0="punarnava.zip"
FILE1="setup.ps1"
FILE2="setup.cmd"
[SourceFiles]
SourceFiles0=$work\
[SourceFiles0]
%FILE0%=
%FILE1%=
%FILE2%=
"@
$sedPath = Join-Path $work 'setup.sed'
Set-Content -Path $sedPath -Value $sed -Encoding ASCII
Remove-Item $out -ErrorAction SilentlyContinue
$p = Start-Process "$env:WINDIR\System32\iexpress.exe" -ArgumentList '/N', '/Q', $sedPath -Wait -PassThru
if (-not (Test-Path $out)) { throw "IExpress did not make the setup ($($p.ExitCode))" }
Add-Type -AssemblyName System.IO.Compression.FileSystem
$names = [IO.Compression.ZipFile]::OpenRead($zip).Entries.FullName
if ($names -match 'real_page') { throw 'The copyrighted test page got into the setup' }
Write-Host ("Made {0} ({1:N1} MB, {2} files of code)" -f $out, ((Get-Item $out).Length / 1MB), $names.Count)
