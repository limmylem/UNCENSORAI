# Notes for Claude

- Every change pushed to `main` must increase the number in `VERSION` (an integer). Installed Mac apps
  auto-update only when that number goes up.
- After changing anything the Mac app ships (app code, `ui/`, `tools/`, `mac/`), rebuild with
  `bash mac/build_app.sh` and copy `dist/Local-AI-Mac.zip` to the repository's top folder.
- The user follows along in plain language and isn't a programmer: explain changes simply.
