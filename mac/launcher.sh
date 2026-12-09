#!/bin/bash
# Local AI Mac app launcher: checks Python and Ollama, sets up once, then opens the app window.
export PATH="/opt/homebrew/bin:/usr/local/bin:/Library/Frameworks/Python.framework/Versions/Current/bin:/usr/bin:/bin:/usr/sbin:/sbin"
RES="$(cd "$(dirname "$0")/../Resources" && pwd)"
DATA="$HOME/Library/Application Support/Local AI"
LOG="$DATA/log.txt"
mkdir -p "$DATA"
exec >>"$LOG" 2>&1
echo "=== Local AI started $(date) ==="

alert() { osascript -e "display alert \"Local AI\" message \"$1\"" >/dev/null; }
offer_download() {  # $1 message, $2 url
  local r
  r=$(osascript -e "button returned of (display dialog \"$1\" with title \"Local AI\" buttons {\"Cancel\", \"Download\"} default button \"Download\")" 2>/dev/null)
  [ "$r" = "Download" ] && open "$2"
}

# 1. Python 3
PY=""
for p in /opt/homebrew/bin/python3 /usr/local/bin/python3 /Library/Frameworks/Python.framework/Versions/Current/bin/python3; do
  [ -x "$p" ] && PY="$p" && break
done
if [ -z "$PY" ] && xcode-select -p >/dev/null 2>&1; then PY=/usr/bin/python3; fi
if [ -z "$PY" ]; then
  offer_download "Local AI needs Python 3 (free). Download and install it, then open Local AI again." "https://www.python.org/downloads/macos/"
  exit 0
fi

# 2. Ollama (runs the AI model)
ollama_up() { curl -s -m 2 http://127.0.0.1:11434/api/version >/dev/null; }
if ! ollama_up; then
  if [ -d /Applications/Ollama.app ] || [ -d "$HOME/Applications/Ollama.app" ]; then
    open -ga Ollama
  elif command -v ollama >/dev/null; then
    (ollama serve >/dev/null 2>&1 &)
  else
    offer_download "Local AI needs Ollama (free), which runs the AI model. Download it, drag it into Applications, open it once, then open Local AI again." "https://ollama.com/download/mac"
    exit 0
  fi
  for _ in $(seq 1 30); do ollama_up && break; sleep 1; done
fi

# 3. Python packages: first launch, or after an update changes them
VENV="$DATA/venv"
if [ ! -x "$VENV/bin/python" ] || ! cmp -s "$RES/app/requirements.txt" "$VENV/.requirements"; then
  osascript -e 'display notification "Setting up. First launch only, takes about a minute." with title "Local AI"'
  rm -rf "$VENV"
  if "$PY" -m venv "$VENV" && "$VENV/bin/pip" install --disable-pip-version-check -q -r "$RES/app/requirements.txt"; then
    cp "$RES/app/requirements.txt" "$VENV/.requirements"
  else
    alert "Setup failed. Check your internet connection and try again. Details: ~/Library/Application Support/Local AI/log.txt"
    exit 1
  fi
fi

# 4. Open the app window
cd "$RES/app" && exec "$VENV/bin/python" desktop.py
