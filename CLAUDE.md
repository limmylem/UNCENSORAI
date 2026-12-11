# Notes for Claude

- Every change pushed to `main` must increase the number in `VERSION` (an integer). Installed Mac apps
  auto-update only when that number goes up.
- After changing anything the Mac app ships (app code, `ui/`, `tools/`, `mac/`), rebuild with
  `bash mac/build_app.sh` and copy `dist/Local-AI-Mac.zip` to the repository's top folder.
- The Windows installer is built by GitHub Actions (`.github/workflows/windows.yml`, on every push) and published
  on the `windows` release with `test-report.txt` (an install-and-start test on Windows). After changing `win/`,
  download the new `Local-AI-Windows-Setup.exe` from that release and copy it to the top folder.
- The user follows along in plain language and isn't a programmer: explain changes simply.
