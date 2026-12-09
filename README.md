# Local AI: a private chat window on your laptop that can search the web

Model: **huihui_ai/qwen3-abliterated:4b-instruct-2507-q4_K_M**, an "abliterated" Qwen3 4B with refusals removed
(about 2.5 GB, runs on laptops with 8 GB of RAM or more).

## Mac app (easiest)
1. Install **Ollama** from https://ollama.com/download/mac, drag it into Applications and open it once.
2. Install **Python 3** from https://www.python.org/downloads/macos/ if you don't have it.
3. Click **Local-AI-Mac.zip** in the file list above, then the **download** button (↓). Unzip it and drag **Local AI** into Applications.
4. The first time, **right-click Local AI and choose Open**. If macOS still blocks it, go to
   System Settings > Privacy & Security and click **Open Anyway**. (The app isn't signed by Apple.)
5. First launch sets itself up (about a minute), then click **Download it** in the window to get the model (2.5 GB, once).

Problems? The log is at `~/Library/Application Support/Local AI/log.txt`.
To rebuild the app from this code: `bash mac/build_app.sh`, then copy `dist/Local-AI-Mac.zip` to the top folder.

## Start it (any computer, without the app)
**Windows:** double-click **`Start Local AI (Windows).bat`**.
The first time, it may install Python and Ollama for you. When it says so, close the window and
double-click the file again. Then it downloads the model (about 2.5 GB, once) and opens the chat window
in your browser.

**Mac:** install Ollama from https://ollama.com/download and Python from https://www.python.org/downloads,
then right-click **`Start Local AI (Mac).command`** and choose **Open**.

**Linux:** run `bash start-mac-linux.sh`.

The chat opens at http://127.0.0.1:7860. Only your laptop can reach it. Keep the black terminal window open
while you chat, and close it to stop the AI.

## Using it
- Type and press **Enter**. Use **Shift+Enter** for a new line.
- **🌐 Web button:** when it is green, the AI searches the internet and reads the top 2 pages for every message.
  When it is off, the AI decides for itself when to search. Small models often skip searching, so turn it on
  for news, prices, recent events or anything after the model was made.
- When it searches the web, it shows "🔎 Searched: …" above the answer.
- **New chat** clears the conversation.
- Prefer the terminal? Run `python assistant.py`.

## Changing the model
Use the dropdown at the top of the chat window to switch between models you've downloaded.
To download another: `ollama pull <model name>`. To make it the default, put its name in `config.json`.
Edit `config.json` and change `"model"`, then run `ollama pull <model name>`.
For less-restricted models, search https://ollama.com/search for `abliterated` and pick one marked **tools**.
With more RAM, try `qwen3:8b` (16 GB) or `qwen3:14b` (32 GB). Set `"think": true` for slower, more careful answers.

## Adding features
Put a new `.py` file in `tools/` with a `TOOL` description and a `run()` function (copy `tools/fetch_page.py`).
It loads automatically the next time you start the AI.

## Files
- `app.py`: the chat window server
- `ui/index.html`: what the chat window looks like
- `brain.py`: talks to the model and runs tools
- `tools/`: the AI's abilities (web search, reading pages)
- `config.json`: settings
