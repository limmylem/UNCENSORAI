# Builds dist\Local-AI-Windows-Setup.exe. Runs on Windows (GitHub Actions does it automatically on every push).
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
Set-Location (Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path))
$version = (Get-Content VERSION | Select-Object -First 1).Trim()
$out = "build\win"
if (Test-Path build) { Remove-Item build -Recurse -Force }
New-Item -ItemType Directory -Force -Path "$out\app" | Out-Null

# the app itself
Copy-Item VERSION, config.json, requirements.txt -Destination "$out\app"
Get-ChildItem *.py | Copy-Item -Destination "$out\app"
Copy-Item tools, ui -Destination "$out\app" -Recurse
Get-ChildItem "$out\app" -Recurse -Directory -Filter __pycache__ | Remove-Item -Recurse -Force
Copy-Item win\launcher.ps1, win\LocalAI.ico -Destination $out

# uv: sets up Python on first run
Invoke-WebRequest "https://github.com/astral-sh/uv/releases/latest/download/uv-x86_64-pc-windows-msvc.zip" -OutFile build\uv.zip -UseBasicParsing
Expand-Archive build\uv.zip -DestinationPath build\uv -Force
Copy-Item (Get-ChildItem build\uv -Recurse -Filter uv.exe | Select-Object -First 1).FullName $out

# "Local AI.exe"
$csc = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
& $csc /nologo /target:winexe /optimize "/win32icon:win\LocalAI.ico" "/out:$out\Local AI.exe" /r:System.Windows.Forms.dll win\LocalAI.cs
if ($LASTEXITCODE -ne 0) { throw "Compiling Local AI.exe failed" }

# the installer
$iscc = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
if (-not (Test-Path $iscc)) {
  choco install innosetup -y --no-progress | Out-Null
}
& $iscc "/DAppVersion=$version" win\installer.iss
if ($LASTEXITCODE -ne 0) { throw "Building the installer failed" }
Write-Host "Built dist\Local-AI-Windows-Setup.exe (version $version)"
