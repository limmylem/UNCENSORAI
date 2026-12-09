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

# 3. Auto-update: if GitHub has a newer version, download it. Never blocks using the app offline.
REPO="limmylem/uncensorai"
BUNDLED="$RES/app"            # the code that came inside the app
UPD="$DATA/app"               # newer code downloaded from GitHub
notify() { osascript -e "display notification \"$1\" with title \"Local AI\"" >/dev/null 2>&1; }
ver() { local v; v=$(tr -dc '0-9' 2>/dev/null < "$1/VERSION"); echo "${v:-0}"; }
CURRENT=$(ver "$UPD"); [ "$(ver "$BUNDLED")" -gt "$CURRENT" ] && CURRENT=$(ver "$BUNDLED")
LATEST=$(curl -fsSL -m 5 "https://raw.githubusercontent.com/$REPO/main/VERSION" 2>/dev/null | tr -dc '0-9')
echo "version: running $CURRENT, latest on GitHub ${LATEST:-unknown}"
if [ -n "$LATEST" ] && [ "$LATEST" -gt "$CURRENT" ]; then
  notify "Updating to version $LATEST…"
  TMP=$(mktemp -d)
  if curl -fsSL -m 180 -o "$TMP/update.zip" "https://github.com/$REPO/archive/refs/heads/main.zip" \
     && unzip -q "$TMP/update.zip" -d "$TMP/x" && NEW=$(echo "$TMP"/x/*) && [ -f "$NEW/app.py" ] && [ -f "$NEW/VERSION" ]; then
    rm -rf "$UPD.old"; [ -d "$UPD" ] && mv "$UPD" "$UPD.old"
    mv "$NEW" "$UPD" && rm -rf "$UPD.old"
    notify "Updated to version $(ver "$UPD")"
  else
    echo "update download failed; using the current version"
  fi
  rm -rf "$TMP"
fi
APPDIR="$BUNDLED"
[ -f "$UPD/app.py" ] && [ "$(ver "$UPD")" -ge "$(ver "$BUNDLED")" ] && APPDIR="$UPD"
echo "running code from $APPDIR"

# 4. Python packages: first launch, or after an update changes them
VENV="$DATA/venv"
if [ ! -x "$VENV/bin/python" ] || ! cmp -s "$APPDIR/requirements.txt" "$VENV/.requirements"; then
  osascript -e 'display notification "Setting up. First launch only, takes about a minute." with title "Local AI"'
  rm -rf "$VENV"
  if "$PY" -m venv "$VENV" && "$VENV/bin/pip" install --disable-pip-version-check -q -r "$APPDIR/requirements.txt"; then
    cp "$APPDIR/requirements.txt" "$VENV/.requirements"
  else
    alert "Setup failed. Check your internet connection and try again. Details: ~/Library/Application Support/Local AI/log.txt"
    exit 1
  fi
fi

# 5. Open the app window (chats are saved in ~/Library/Application Support/Local AI/chats)
export LOCALAI_DATA="$DATA"
export LOCALAI_BUNDLE="$(cd "$RES/.." && cd .. && pwd)"   # the .app, so voice can check its microphone permission
cd "$APPDIR" && exec "$VENV/bin/python" desktop.py
