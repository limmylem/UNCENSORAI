#!/usr/bin/env bash
# Double-click (Mac: right-click > Open) or run: bash start-mac-linux.sh
cd "$(dirname "$0")"

if ! command -v python3 >/dev/null; then
  echo "Python 3 is not installed. Get it from https://www.python.org/downloads then run this again."; exit 1
fi
if ! command -v ollama >/dev/null; then
  if [ "$(uname)" = "Darwin" ]; then
    echo "Ollama is not installed. Download it from https://ollama.com/download, open it once, then run this again."; exit 1
  fi
  echo "Installing Ollama..."; curl -fsSL https://ollama.com/install.sh | sh
fi
if ! ollama list >/dev/null 2>&1; then
  echo "Starting Ollama..."; (ollama serve >/dev/null 2>&1 &) ; sleep 3
fi

[ -d .venv ] || python3 -m venv .venv
. .venv/bin/activate
echo "Installing Python packages (first run only)..."
pip install --quiet --disable-pip-version-check -r requirements.txt

echo "Making sure the AI model is downloaded (first time only, picked to suit this computer's memory)..."
ollama pull "$(python -c "import brain;print(brain.pick_model()['model'] if brain.CONFIG['model']=='auto' else brain.CONFIG['model'])")"

echo "Starting the chat window..."
python app.py
