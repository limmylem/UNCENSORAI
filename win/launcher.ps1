# Local AI for Windows. "Local AI.exe" runs this (hidden). The first time, it sets everything up: a private
# copy of Python, the app's parts and the free Ollama app that runs the AI. Every time, it checks GitHub for a
# newer version of Local AI, then opens the app. Everything is kept in %LOCALAPPDATA%\Local AI.
param([switch]$SetupOnly)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"   # downloads are much faster without the progress bar
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$REPO = "limmylem/uncensorai"
$HERE = Split-Path -Parent $MyInvocation.MyCommand.Path
$DATA = Join-Path $env:LOCALAPPDATA "Local AI"
$LOG = Join-Path $DATA "log.txt"
$BUNDLED = Join-Path $HERE "app"
$UPD = Join-Path $DATA "app"
$VENV = Join-Path $DATA "venv"
$PY = Join-Path $VENV "Scripts\python.exe"
$UV = Join-Path $HERE "uv.exe"
New-Item -ItemType Directory -Force -Path $DATA | Out-Null
$env:LOCALAI_DATA = $DATA
$env:UV_PYTHON_INSTALL_DIR = Join-Path $DATA "python"
$env:UV_CACHE_DIR = Join-Path $DATA "uv-cache"
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"
Add-Type -AssemblyName System.Windows.Forms, System.Drawing

function Log($text) { Add-Content -Path $LOG -Value ("[" + (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + "] " + $text) -Encoding UTF8 }
function Q($s) { '"' + $s + '"' }
function Ver($dir) {
  try { return [int]((Get-Content (Join-Path $dir "VERSION") -ErrorAction Stop | Select-Object -First 1).Trim()) } catch { return 0 }
}

# a small "please wait" window for the slow first-time steps
$script:form = $null
function Status($text) {
  Log $text
  if ($SetupOnly) { Write-Host $text; return }
  if (-not $script:form) {
    $f = New-Object Windows.Forms.Form
    $f.Text = "Local AI"; $f.Width = 480; $f.Height = 160; $f.StartPosition = "CenterScreen"
    $f.FormBorderStyle = "FixedDialog"; $f.MaximizeBox = $false; $f.MinimizeBox = $true
    try { $f.Icon = New-Object Drawing.Icon (Join-Path $HERE "LocalAI.ico") } catch {}
    $l = New-Object Windows.Forms.Label
    $l.Dock = "Fill"; $l.TextAlign = "MiddleCenter"; $l.Font = New-Object Drawing.Font("Segoe UI", 10)
    $f.Controls.Add($l); $f.Show(); $script:form = $f; $script:label = $l
  }
  $script:label.Text = $text
  [Windows.Forms.Application]::DoEvents()
}
function Pump { if ($script:form) { [Windows.Forms.Application]::DoEvents() } }
function Fail($text) {
  Log "ERROR: $text"
  if ($script:form) { $script:form.Close() }
  if ($SetupOnly) { Write-Host "ERROR: $text"; exit 1 }
  [Windows.Forms.MessageBox]::Show("$text`n`nDetails are in: $LOG", "Local AI", "OK", "Error") | Out-Null
  exit 1
}

# run a program without a window, keeping the "please wait" window responsive
function Run($exe, $arguments, $what) {
  Log "> $exe $arguments"
  $psi = New-Object Diagnostics.ProcessStartInfo $exe, $arguments
  $psi.UseShellExecute = $false; $psi.CreateNoWindow = $true
  $psi.RedirectStandardOutput = $true; $psi.RedirectStandardError = $true
  $p = [Diagnostics.Process]::Start($psi)
  $out = $p.StandardOutput.ReadToEndAsync(); $err = $p.StandardError.ReadToEndAsync()
  while (-not $p.HasExited) { Pump; Start-Sleep -Milliseconds 150 }
  $p.WaitForExit()
  Add-Content -Path $LOG -Value ($out.Result + $err.Result) -Encoding UTF8
  if ($p.ExitCode -ne 0) {
    $last = (($err.Result + $out.Result).Trim() -split "`n" | Where-Object { $_.Trim() } | Select-Object -Last 1)
    throw "$what failed: $last"
  }
}

function Download($url, $dest, $timeout) {
  $job = Start-Job -ScriptBlock {
    param($u, $d, $t)
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $ProgressPreference = "SilentlyContinue"
    Invoke-WebRequest -Uri $u -OutFile $d -UseBasicParsing -TimeoutSec $t
  } -ArgumentList $url, $dest, $timeout
  while ($job.State -eq "Running") { Pump; Start-Sleep -Milliseconds 200 }
  Receive-Job $job -ErrorAction Stop | Out-Null
  Remove-Job $job
}

try {
  Log "---- Local AI launcher (Windows) ----"

  # 1. which copy of the app to run: the one installed, or a newer one downloaded by an update
  $APPDIR = $BUNDLED
  if ((Test-Path (Join-Path $UPD "app.py")) -and ((Ver $UPD) -ge (Ver $BUNDLED))) { $APPDIR = $UPD }

  # 2. updates: if GitHub has a newer version, download it
  if (-not $env:LOCALAI_NO_UPDATE) {
    try {
      $latest = [int](((Invoke-WebRequest -Uri "https://raw.githubusercontent.com/$REPO/main/VERSION" -UseBasicParsing -TimeoutSec 5).Content).Trim())
    } catch { $latest = 0 }
    if ($latest -gt (Ver $APPDIR)) {
      Status "Updating Local AI to version $latest..."
      $tmp = Join-Path $env:TEMP ("localai-update-" + [guid]::NewGuid().ToString("N"))
      try {
        New-Item -ItemType Directory -Force -Path $tmp | Out-Null
        Download "https://github.com/$REPO/archive/refs/heads/main.zip" (Join-Path $tmp "update.zip") 300
        Expand-Archive -Path (Join-Path $tmp "update.zip") -DestinationPath (Join-Path $tmp "x") -Force
        $new = Get-ChildItem (Join-Path $tmp "x") -Directory | Select-Object -First 1
        if ($new -and (Test-Path (Join-Path $new.FullName "app.py"))) {
          if (Test-Path $UPD) { Remove-Item $UPD -Recurse -Force }
          Move-Item $new.FullName $UPD
          $APPDIR = $UPD
          Log "Updated to version $latest"
        }
      } catch { Log "Update failed (carrying on with the current version): $_" }
      finally { Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue }
    }
  }
  Log "Running the app from $APPDIR (version $(Ver $APPDIR))"

  # 3. a private copy of Python 3.12 (first time only)
  if (-not (Test-Path $PY)) {
    Status "Setting up Local AI (first time only)...`nDownloading Python: about a minute."
    if (Test-Path $VENV) { Remove-Item $VENV -Recurse -Force }
    Run $UV ("venv --seed --python 3.12 " + (Q $VENV)) "Setting up Python"
  }

  # 4. the app's parts (first time, and again whenever the list changes)
  $req = Join-Path $APPDIR "requirements.txt"
  $hash = (Get-FileHash $req -Algorithm SHA256).Hash
  $hashFile = Join-Path $DATA "requirements.hash"
  $old = if (Test-Path $hashFile) { (Get-Content $hashFile -Raw).Trim() } else { "" }
  if ($hash -ne $old) {
    Status "Setting up Local AI (first time only)...`nInstalling the app's parts: a few minutes."
    Run $UV ("pip install --python " + (Q $PY) + " -r " + (Q $req)) "Installing the app's parts"
    Set-Content -Path $hashFile -Value $hash
  }

  # 5. Ollama, the free app that runs the AI model
  if (-not $env:LOCALAI_NO_OLLAMA) {
    $ollama = (Get-Command ollama -ErrorAction SilentlyContinue).Source
    if (-not $ollama) {
      $guess = Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe"
      if (Test-Path $guess) { $ollama = $guess }
    }
    if (-not $ollama) {
      if ($script:form) { $script:form.Hide() }
      $answer = [Windows.Forms.MessageBox]::Show("Local AI needs Ollama, the free app that runs the AI on this computer.`n`nInstall it now? (About 1 GB. It runs quietly in the background.)", "Local AI", "OKCancel", "Information")
      if ($answer -ne "OK") { exit 0 }
      Status "Installing Ollama... (a few minutes)"
      $setup = Join-Path $env:TEMP "OllamaSetup.exe"
      try {
        Download "https://ollama.com/download/OllamaSetup.exe" $setup 900
        Run $setup "/VERYSILENT /NORESTART /SUPPRESSMSGBOXES" "Installing Ollama"
      } catch {
        Start-Process "https://ollama.com/download/windows"
        Fail "Couldn't install Ollama automatically ($_).`n`nYour browser is opening the Ollama download page: install it, then open Local AI again."
      }
      $ollama = Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe"
    }
    # make sure it's running
    $up = $false
    try { Invoke-WebRequest -Uri "http://127.0.0.1:11434/api/version" -UseBasicParsing -TimeoutSec 2 | Out-Null; $up = $true } catch {}
    if (-not $up) {
      Status "Starting Ollama..."
      $trayApp = Join-Path (Split-Path $ollama) "ollama app.exe"
      if (Test-Path $trayApp) { Start-Process $trayApp } else { Start-Process $ollama -ArgumentList "serve" -WindowStyle Hidden }
      for ($i = 0; $i -lt 60 -and -not $up; $i++) {
        Pump; Start-Sleep -Milliseconds 500
        try { Invoke-WebRequest -Uri "http://127.0.0.1:11434/api/version" -UseBasicParsing -TimeoutSec 2 | Out-Null; $up = $true } catch {}
      }
      if (-not $up) { Log "Ollama didn't answer yet; the app will say if it's still not running." }
    }
  }

  if ($SetupOnly) { Write-Host "Setup complete."; exit 0 }

  # 6. open the app (the AI model itself is downloaded from inside the app, with a progress bar)
  if ($script:form) { $script:form.Close() }
  Log "Starting the app"
  $cmd = "/d /c " + (Q ((Q $PY) + " -u " + (Q (Join-Path $APPDIR "desktop.py")) + " >> " + (Q $LOG) + " 2>&1"))
  $psi = New-Object Diagnostics.ProcessStartInfo "cmd.exe", $cmd
  $psi.UseShellExecute = $false; $psi.CreateNoWindow = $true; $psi.WorkingDirectory = $APPDIR
  [Diagnostics.Process]::Start($psi) | Out-Null
} catch {
  Fail "Local AI couldn't start: $_`n`nCheck the internet connection and try again."
}
