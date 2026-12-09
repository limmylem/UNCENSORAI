#!/bin/bash
# Builds "dist/Local AI.app" and "dist/Local-AI-Mac.zip" from this repository.
set -e
cd "$(dirname "$0")/.."
APP="dist/Local AI.app"
rm -rf "$APP" dist/Local-AI-Mac.zip
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources/app"
cp mac/Info.plist "$APP/Contents/"
cp mac/launcher.sh "$APP/Contents/MacOS/Local AI"
chmod +x "$APP/Contents/MacOS/Local AI"
cp mac/AppIcon.icns "$APP/Contents/Resources/"
cp -R VERSION app.py brain.py chats.py desktop.py config.json requirements.txt tools ui "$APP/Contents/Resources/app/"
find "$APP" -name __pycache__ -prune -exec rm -rf {} +
cd dist
if command -v ditto >/dev/null; then ditto -c -k --keepParent "Local AI.app" Local-AI-Mac.zip
else zip -qry Local-AI-Mac.zip "Local AI.app"; fi
echo "Built dist/Local AI.app and dist/Local-AI-Mac.zip"
