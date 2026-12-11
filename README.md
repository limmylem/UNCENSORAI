# Local AI: a private chat window on your laptop that can search the web

Model: picked automatically to suit your computer's memory, from 4B up to 30B uncensored
("abliterated") Qwen3 models. See "Which model it uses" below.

## Mac app (easiest)
1. Install **Ollama** from https://ollama.com/download/mac, drag it into Applications and open it once.
2. Install **Python 3** from https://www.python.org/downloads/macos/ if you don't have it.
3. Click **Local-AI-Mac.zip** in the file list above, then the **download** button (↓). Unzip it and drag **Local AI** into Applications.
4. The first time, **right-click Local AI and choose Open**. If macOS still blocks it, go to
   System Settings > Privacy & Security and click **Open Anyway**. (The app isn't signed by Apple.)
5. First launch sets itself up (about a minute), then downloads the AI model inside the window (once).

**Updates are automatic:** each time you open the app, it checks this repository and downloads the
newest version if there is one. The version number is shown at the top right of the window.

Chats, attached files, memory and settings are saved in `~/Library/Application Support/Local AI`.
Problems? The log is at `~/Library/Application Support/Local AI/log.txt`.
To rebuild the app from this code: `bash mac/build_app.sh`, then copy `dist/Local-AI-Mac.zip` to the top folder.

## Windows app
1. Click **Local-AI-Windows-Setup.exe** in the file list above, then the **download** button (↓).
   (It's also on the [Windows release page](https://github.com/limmylem/UNCENSORAI/releases/tag/windows).)
2. Double-click it. If Windows says "Windows protected your PC", click **More info**, then **Run anyway**
   (the app isn't signed by Microsoft). No administrator password is needed.
3. Local AI opens by itself. The first time, it sets itself up (a few minutes): a private copy of Python, the
   app's parts, and **Ollama** (the free app that runs the AI; it asks first). Then it downloads the AI
   model inside the window (once).

It's in the Start menu and on the desktop. **Ctrl+Alt+Space** brings it to the front from any app, and
**Ctrl+Alt+S** asks about your screen. Updates are automatic, as on the Mac.
Everything works as on the Mac except Reminders, Calendar, Mail, making pictures and the writing helper
(those use Mac-only apps). Data is kept in `%LOCALAPPDATA%\Local AI`; the log is `log.txt` there.
The installer is built and tested automatically on a Windows computer by GitHub (`win/build_win.ps1`).

## Start it (any computer, without the app)
**Windows (without the installer):** double-click **`Start Local AI (Windows).bat`**.
The first time, it may install Python and Ollama for you. When it says so, close the window and
double-click the file again. Then it downloads the model (once) and opens the chat window
in your browser.

**Mac:** install Ollama from https://ollama.com/download and Python from https://www.python.org/downloads,
then right-click **`Start Local AI (Mac).command`** and choose **Open**.

**Linux:** run `bash start-mac-linux.sh`.

The chat opens at http://127.0.0.1:7860. Only your laptop can reach it. Keep the black terminal window open
while you chat, and close it to stop the AI.

## Using it
- Type and press **Enter**. Use **Shift+Enter** for a new line.
- **Auto / 🌐 Web / 📚 Research / 📂 My files** (above the message box):
  - **Auto**: the AI decides when to search the web.
  - **Web**: a quick search and read of the top 3 pages for every message.
  - **Research**: it plans several searches, reads up to 8 pages and writes a detailed report with
    headings, tables and numbered sources. Takes a minute or two.
  - **My files**: answers from your own documents (see below).
- **🩺 Health check:** Settings > Health check > **Check everything** tests every feature on your Mac (the AI, web
  search, voice, pictures, screen, Reminders, Calendar, Mail, shortcuts, phone, backups) and shows ✅ or ❌ with a
  plain-English fix for anything that isn't working.
- **🐞 Something went wrong:** in Settings, or the **🐞 Report this problem** link under any error. It makes a
  short report (version, settings, recent errors and the log; no chats, files or memories), saves it in
  Downloads/Local AI and copies it, ready to paste to Claude.
- **🧰 Tools** (top right):
  - **📚 Learn a topic:** type what you'd like to learn ("investing basics", "Spanish for holidays"). It plans a
    short course and teaches one lesson at a time, each ending with a quick quiz. Press **✓ Done: next lesson**
    when you're ready; your progress is saved.
  - **🗂️ Tidy a folder:** choose a messy folder like Downloads or Desktop. The AI suggests sub-folders (by what the
    files are about), you untick or rename any, then click **Tidy it**. **↩︎ Undo it** puts everything back.
  - **🌙 Scheduled jobs:** jobs it does by itself at set times, e.g. "every Sunday at 9pm, find the best deals on
    running shoes under £100". Results appear in the 🌙 Scheduled jobs project with a notification, and can be
    emailed to you. Local AI must be open (if the Mac was asleep, the job runs when it wakes).
- **🎵 Recordings:** attach a podcast, voice memo, meeting recording or video (MP3, M4A, WAV, MP4, MOV…, up to
  150 MB) and ask "summarise this" or "what did they say about…". It's transcribed on your Mac (nothing is
  uploaded), and the full transcript is saved in Downloads/Local AI.
- **🧑‍💻 Code:** pick the Code mode and choose a code folder. Ask it to explain the code, find a bug or make a change.
  It reads the files itself, and every change is shown first (red = removed, green = added): click **✓ Apply** or
  **Skip**. Applied changes can be undone.
- **🧠 Deep think**: the AI reasons step by step before answering. Slower, but better for hard questions.
  Click "Thought for …s" above an answer to read its reasoning.
- **Past chats** are saved automatically and listed in the sidebar (☰ shows or hides it). Hover a chat and
  click ✕ twice to delete it. **Cmd+N** starts a new chat.
- **■ Stop** (or Esc) stops an answer partway. Hover a message for **Copy**, **✏️ Edit** (change your
  message and resend it) or **↻ Regenerate** (get a different answer).
- The dropdown at the top switches between downloaded models.
- **📎 Files and pictures:** click 📎 or drag files onto the window to attach PDFs, Word documents (.docx),
  text files or pictures (PNG, JPEG, HEIC, GIF, WebP), then ask about them ("summarise this", "what does page 12 say
  about costs?", "what's in this photo?"). Files stay available for the rest of that chat. Long files work too:
  it picks the parts most related to your question. Pictures use a separate picture model, which is downloaded
  automatically the first time if your model can't see pictures itself (the default Qwen3.5 models can).
- **📂 My files:** in Settings > My files, click **Add a folder** (for example Documents, or a work folder).
  The app reads the PDFs, Word, Excel, text and code files in it (on your Mac, with a small 300 MB search model
  downloaded once), then the AI can answer from them: use the **📂 My files** button, or just ask in Auto mode.
  Answers show which files they came from; click one to open it. New and changed files are picked up each time
  the app opens, or click **Re-scan**.
- **📄 Word and Excel files:** ask for "a Word document", "a CV", "a spreadsheet of…" and the AI saves a real
  .docx or .xlsx file in **Downloads/Local AI**, with Open and Show in Finder buttons. **⤓ Word** under any
  answer saves that answer as a Word document.
- **📱 iPhone voice:** on your phone, tap **🔊 Speak answers** to hear every answer in the natural voice, and use
  the 🎤 on the iPhone keyboard to talk instead of typing.
- **📱 iPhone and iPad:** in Settings > Use it on your phone, choose a passcode and turn it on. Scan the QR code
  with your iPhone's camera (same Wi-Fi), sign in, then tap Share › Add to Home Screen. The AI still runs on your
  Mac, so the Mac must be awake with Local AI open. If macOS asks about incoming connections, click Allow.
- **🎨 Pictures:** say "draw a fox in the snow", "make me a wallpaper of…" or "design a logo for…". The picture is
  made on your Mac with the Z-Image Turbo model (run by mflux, Apple's MLX engine), shown in the chat and saved in
  **Downloads/Local AI/Pictures**. Ask for changes ("now make it at night") or click ↻ Regenerate for another
  version. The first picture sets things up: the picture tools (about 1.5 GB) and the picture model (about 6 GB)
  are downloaded once, which takes a while. After that a picture takes about 30–60 seconds on an M3. Needs an
  Apple silicon Mac (M1 or newer).
- **🖼️ Change your photos:** attach a photo and say what to change: "put him in a suit and tie", "make the sky a
  sunset", "remove the person on the left", "give her a red hat", "make it look like an oil painting". It keeps the
  face, pose and background and changes only what you asked (FLUX.2 Klein, a photo-editing model: about 4.3 GB,
  downloaded the first time). Then keep going: "now make the tie red" changes the new version. Asking a question
  about a photo ("what breed is this dog?") just answers it. Mac with Apple silicon only.
- **🖥️ Look at my screen:** press **Option+Shift+S** in any app (or the 🖥️ button by the message box) and a
  screenshot is attached to a new message: ask "what does this error mean?" or "summarise this page". The first
  time, allow Local AI in System Settings > Privacy & Security > Screen Recording.
- **📺 YouTube and web links:** paste a link in your message, e.g. "summarise this https://youtube.com/…" or "what
  does this article say about prices? https://…". The video's captions or the page's text are attached to the chat,
  so you can keep asking about it. Long videos work too.
- **📷 Text in photos and scans:** pictures you attach (screenshots, receipts, letters, iPhone HEIC photos) and
  scanned PDFs are read with your Mac's built-in text recognition, offline.
- **📅 Reminders and Calendar:** "remind me to call the garage Friday at 10", "put dentist on Tuesday at 3pm in my
  calendar", "what's on my calendar this week?". Reminders and events go into your Mac's own Reminders and Calendar
  apps, so they show up on your iPhone too. The first time, macOS asks to let Local AI control Reminders/Calendar:
  click OK. (If it never asks, download the latest app once.)
- **💾 Backup:** Settings > Backup saves your chats, files, memory and settings in one file in iCloud Drive (or
  Downloads if iCloud Drive is off), automatically every week. **Restore from a backup…** brings them back, e.g.
  on a new Mac.
- **🤖 Do it for me:** pick this mode and give it a whole job, e.g. "compare the 5 best electric cars under £30k
  and make me a spreadsheet". It writes a plan, then searches, reads pages, calculates (asking before it runs code)
  and saves files by itself, showing each step. Takes a few minutes.
- **✍️ Fix my writing anywhere (Mac):** select text in any app (Mail, Notes, a website) and press
  **Option+Shift+Space**. A small window offers Fix spelling & grammar, Improve, Formal, Friendly, Shorter, Longer
  or Translate; then **Replace** puts the new text back. To grab and paste automatically, allow Local AI in System
  Settings > Privacy & Security > Accessibility; without that, copy the text first (Cmd+C) and paste the result
  (Cmd+V). Also in the menu-bar icon.
- **⚡ Speed:** recent Ollama versions run models much faster on Apple silicon (Apple's MLX engine). If yours is
  older, the app suggests updating it from ollama.com.
- **☀️ Daily briefing:** in Settings, choose a time, your topics (for example "UK news, Premier League, AI")
  and your town for the weather. Every day the AI reads the latest news and writes you a short briefing in the
  **☀️ Daily briefings** project, with a Mac notification. If the Mac is asleep at that time, it's written when
  you next open Local AI. **Write one now** makes one straight away.
- **✨ Menu bar icon:** Local AI puts an icon in the Mac's menu bar (top right) with Show, New chat, Daily
  briefing and Quit. Turn it off in Settings.
- **🧠 Models:** Settings > Models offers several uncensored models: Qwen3.5 9B (recommended), Qwen3.5 4B
  (fastest), Gemma 4 12B (writing) and Qwen3 14B (reasoning and code). Download one and click **Use**; your choice
  is remembered. Delete models you don't use to free up space.
- **✅ Double-check:** under the latest answer, checks it against fresh web sources and tells you what was right
  and what was wrong, with a corrected answer if needed.
- **📧 Email helper:** "draft a reply to Sam's last email saying I can't make Friday" or "email john@… about…".
  It can look through your Mail inbox and opens a ready-to-send draft in Mail. It never sends anything: you check
  it and press Send. The first time, macOS asks to let Local AI control Mail.
- **⚡ Speed display:** each answer shows how fast it was written. Settings > Speed can keep the AI ready all the
  time, so the first reply after a break starts straight away.
- **💾 Memory:** say "remember that …" in any chat and it's remembered in every future chat. It also picks up
  facts you mention about yourself (marked ✨ in Settings > Memory, where you can delete them or turn this off).
  Very long chats stay on track: older messages are summarised so the AI doesn't forget what you were doing.
- **📁 Projects** (in the sidebar): group chats into folders. Each project has its own instructions and files that
  every chat in it knows about, for example your car's manual in a "Car" project.
- **🎭 Personas** (menu next to the message box): switch between saved personalities like "Blunt expert" or
  "Patient teacher". Add and edit your own in Settings.
- **🧮 Calculator and data:** for maths, spreadsheets (CSV, Excel .xlsx) and charts, the AI writes Python code and
  shows it to you; nothing runs until you click **▶ Run**. Results and charts appear in the chat. You can turn
  this off in Settings. The code runs on your Mac with your permissions, so only run code you're happy with.
- **🔍 Search chats** with the box in the sidebar: it searches titles and every message.
- **🔊 Read aloud** under any answer, and Talk mode, can use a **natural voice** that sounds like a real person
  (Kokoro, made on your Mac). In Settings > Voice, click **Download natural voices** (about 500 MB, once), pick a
  voice and click ▶ Try it. On your phone, Read aloud uses the same voice.
- **🎤 Dictate:** click 🎤 by the message box, speak, and your words are typed in for you.
- **🎙️ Talk:** hands-free voice chat. Just talk; when you pause it answers out loud, then listens again.
  Press **End** or Esc to stop. Speech is turned into text on your Mac (Whisper); the first use installs the
  voice tools and downloads the speech model (about 500 MB), and macOS asks for microphone permission.
  Voice needs app version 7 or later: if you installed the app before that, download it again once.
- **⌨️ Option+Space** brings Local AI to the front from any app, ready to type; press it again to hide it.
  Turn it off in Settings.
- **⤓ Export** saves the open chat as a web page in Downloads and opens it; use File > Print > Save as PDF
  there for a PDF.
- **⚙️ Settings** (or Cmd+,): theme (dark, light or match your Mac), personas, answer length, creativity, which mode new chats start in, the AI's personality
  and instructions, and the list of things it remembers (add, delete, or forget everything).
- Prefer the terminal? Run `python assistant.py`.

## Which model it uses
With `"model": "auto"` in `config.json` (the default), the app picks the smartest uncensored
(abliterated) Qwen3.5 model that fits your computer's memory, and downloads it on first launch. Qwen3.5 can
also see pictures itself. It needs a recent Ollama (0.17.5 or newer): if the download fails, update Ollama from
ollama.com.

| Memory (RAM) | Model | Download |
|---|---|---|
| under 12 GB | `huihui_ai/qwen3.5-abliterated:4b` | 3.5 GB |
| 12–29 GB | `huihui_ai/qwen3.5-abliterated:9b` | 6.6 GB |
| 30 GB+ | `huihui_ai/qwen3.5-abliterated:27b` | 17 GB |

To force a specific model, put its name in `"model"` in `config.json`.

## Adding features
Put a new `.py` file in `tools/` with a `TOOL` description and a `run()` function (copy `tools/fetch_page.py`).
It loads automatically the next time you start the AI.

## Files
- `app.py`: the chat window server
- `ui/index.html`: what the chat window looks like
- `brain.py`: talks to the model and runs tools
- `tools/`: the AI's abilities (web search, reading pages, saving files, searching your files)
- `library.py`: the My files search index; `docs.py`: Word/Excel saving; `phone.py`: phone access;
  `briefing.py`: the daily briefing; `pictures.py`: making pictures; `links.py`: YouTube/web links;
  `ocr.py`: text in photos and scans; `macapps.py`: Reminders and Calendar; `backup.py`: backups; `writer.py`: the writing helper; `speech.py`: the natural voice;
  `screen.py`: screenshots
- `config.json`: settings

## Releasing an update
Increase the number in `VERSION` with every change pushed to `main`. Mac apps see the new number on
their next launch and download the update. Changes to `mac/launcher.sh` or `mac/Info.plist` are the
exception: they need a new app download, so rebuild with `bash mac/build_app.sh` and copy
`dist/Local-AI-Mac.zip` to the top folder. Windows installs update the same way; changes to `win/` need a new
installer: GitHub builds it automatically (the "Windows app" action) and puts it on the `windows` release. Copy
it to the top folder as `Local-AI-Windows-Setup.exe`.
