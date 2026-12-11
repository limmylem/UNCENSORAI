# Installs the freshly built installer on a GitHub Windows computer and checks that Local AI really starts:
# Python is set up, the app's parts install, "Local AI.exe" opens the app, and its server answers.
# (Ollama and updates are skipped: there's no AI model on the test computer.)
$ErrorActionPreference = "Continue"
$env:LOCALAI_NO_OLLAMA = "1"; $env:LOCALAI_NO_UPDATE = "1"
$report = Join-Path (Get-Location) "test-report.txt"
function Say($t) { Write-Host $t; Add-Content $report $t -Encoding UTF8 }
Set-Content $report "Local AI Windows test, $(Get-Date -Format u)" -Encoding UTF8
$ok = $true

Start-Process "dist\Local-AI-Windows-Setup.exe" -ArgumentList "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /TASKS=desktopicon" -Wait
$appDir = Join-Path $env:LOCALAPPDATA "Programs\Local AI"
foreach ($f in "Local AI.exe", "launcher.ps1", "uv.exe", "LocalAI.ico", "app\app.py", "app\ui\index.html") {
  $there = Test-Path (Join-Path $appDir $f); Say "installed $f : $there"; if (-not $there) { $ok = $false }
}
Say ("Start menu shortcut: " + (Test-Path "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Local AI.lnk"))
Say ("Desktop shortcut: " + (Test-Path "$env:USERPROFILE\Desktop\Local AI.lnk"))

$t0 = Get-Date
& powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $appDir "launcher.ps1") -SetupOnly
Say "first-time setup: exit $LASTEXITCODE in $([int]((Get-Date) - $t0).TotalSeconds)s"
if ($LASTEXITCODE -ne 0) { $ok = $false }

$data = Join-Path $env:LOCALAPPDATA "Local AI"
Remove-Item (Join-Path $data "port.txt") -ErrorAction SilentlyContinue
Start-Process (Join-Path $appDir "Local AI.exe")
$port = $null
for ($i = 0; $i -lt 120 -and -not $port; $i++) {
  Start-Sleep 1
  if (Test-Path (Join-Path $data "port.txt")) { $port = (Get-Content (Join-Path $data "port.txt")).Trim() }
}
Say "app started: port $port"
if ($port) {
  Start-Sleep 3
  try { Say ("status: " + (Invoke-WebRequest "http://127.0.0.1:$port/api/status" -UseBasicParsing -TimeoutSec 20).Content) } catch { Say "status FAILED: $_"; $ok = $false }
  try { $page = (Invoke-WebRequest "http://127.0.0.1:$port/" -UseBasicParsing -TimeoutSec 20).Content; Say ("page: " + $page.Length + " bytes, has Tools button: " + $page.Contains("toolsbtn")) } catch { Say "page FAILED: $_"; $ok = $false }
  try { Say ("models: " + (Invoke-WebRequest "http://127.0.0.1:$port/api/models" -UseBasicParsing -TimeoutSec 20).Content.Substring(0, 200)) } catch { Say "models FAILED: $_" }
  try {
    $h = Invoke-WebRequest "http://127.0.0.1:$port/api/health" -Method POST -Body "{}" -UseBasicParsing -TimeoutSec 180 -Headers @{Origin = "http://127.0.0.1:$port"}
    Say "health check:"; Say $h.Content
  } catch { Say "health FAILED: $_"; $ok = $false }
  try {
    $b = '{"name":"note.txt","data":"' + [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes("Tyres: 33 psi front.")) + '"}'
    Say ("upload: " + (Invoke-WebRequest "http://127.0.0.1:$port/api/upload" -Method POST -Body $b -UseBasicParsing -TimeoutSec 20).Content)
  } catch { Say "upload FAILED: $_"; $ok = $false }
  try { $r = (Invoke-WebRequest "http://127.0.0.1:$port/api/report" -Method POST -Body '{"what":"windows test"}' -UseBasicParsing -TimeoutSec 30).Content; Say "report: $r" } catch { Say "report FAILED: $_" }
  # a second launch should not start a second copy
  Start-Process (Join-Path $appDir "Local AI.exe"); Start-Sleep 25
  $n = @(Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like "*desktop.py*" -and $_.Name -eq "python.exe" }).Count
  Say "copies running after a second launch: $n"
} else { $ok = $false }
Say "---- log.txt ----"
if (Test-Path (Join-Path $data "log.txt")) { Get-Content (Join-Path $data "log.txt") -Tail 120 | ForEach-Object { Add-Content $report $_ -Encoding UTF8 } }
Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like "*desktop.py*" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Say ("RESULT: " + $(if ($ok) { "PASS" } else { "FAIL" }))
if (-not $ok) { exit 1 }
