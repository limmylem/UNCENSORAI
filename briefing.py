"""The daily briefing: once a day, at the time chosen in Settings, the AI searches the news on the user's topics
(and the weather), writes a short briefing and saves it as a chat in the "☀️ Daily briefings" project.
If the Mac was off or asleep at that time, it's written the next time the app is open."""
import datetime
import subprocess
import sys
import threading
import time
import urllib.parse

import chats
import projects
import settings
from storage import read_json, write_json

PROJECT_NAME = "☀️ Daily briefings"
running = threading.Event()


def _state():
    return read_json("briefing.json", {"project_id": None, "last_date": None, "last_chat": None})


def latest():
    s = _state()
    return {"chat_id": s.get("last_chat"), "date": s.get("last_date"), "running": running.is_set()}


def _project_id():
    s = _state()
    if not projects.get(s.get("project_id")):
        p = projects.save({"name": PROJECT_NAME, "instructions": "Daily news briefings written by Local AI."})
        s["project_id"] = p["id"]
        write_json("briefing.json", s)
    return s["project_id"]


def weather(location):
    """Today's weather from wttr.in as one line, or '' if it can't be fetched."""
    if not location.strip():
        return ""
    import requests
    try:
        j = requests.get(f"https://wttr.in/{urllib.parse.quote(location)}?format=j1", timeout=10,
                         headers={"User-Agent": "curl/8"}).json()
        now, today = j["current_condition"][0], j["weather"][0]
        rain = max(int(h.get("chanceofrain", 0)) for h in today.get("hourly", [{}]))
        return (f"Weather in {location}: now {now['weatherDesc'][0]['value'].strip()}, {now['temp_C']}°C "
                f"(feels like {now['FeelsLikeC']}°C). Today: high {today['maxtempC']}°C, low {today['mintempC']}°C, "
                f"{rain}% chance of rain.")
    except Exception as e:
        print("weather:", e)
        return ""


WIN_TOAST = r"""
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null
$t = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02)
$x = $t.GetElementsByTagName('text'); $x.Item(0).AppendChild($t.CreateTextNode('Local AI')) > $null
[Console]::InputEncoding = [Text.Encoding]::UTF8
$x.Item(1).AppendChild($t.CreateTextNode([Console]::In.ReadToEnd())) > $null
$app = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app).Show([Windows.UI.Notifications.ToastNotification]::new($t))
"""


def notify(text):
    if sys.platform == "win32":
        try:
            p = subprocess.Popen(["powershell", "-NoProfile", "-Command", WIN_TOAST], stdin=subprocess.PIPE,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x08000000)
            p.stdin.write(text.encode("utf-8"))
            p.stdin.close()
        except Exception as e:
            print("notify:", e)
    if sys.platform == "darwin":
        safe = text.replace("\\", "").replace('"', "'")
        subprocess.Popen(["osascript", "-e", f'display notification "{safe}" with title "Local AI"'],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def write(brain):
    """Research and write today's briefing. Returns the new chat's id. Call while holding the app's answer lock."""
    b = settings.get()["briefing"]
    topics = [t.strip() for t in b["topics"].split(",") if t.strip()][:6] or ["World news"]
    today = datetime.date.today()
    nice_date = today.strftime("%A %-d %B %Y") if sys.platform != "win32" else today.strftime("%A %d %B %Y")
    chat = chats.new()
    chat["project_id"] = _project_id()
    chat["title"] = "☀️ Briefing · " + today.strftime("%a %-d %b" if sys.platform != "win32" else "%a %d %b")
    reply = {"role": "assistant", "content": "", "thinking": "", "tools": [], "mode": "research", "code": []}
    chat["turns"] = [{"role": "user", "content": f"My daily briefing for {nice_date}. Topics: {', '.join(topics)}"
                                                 + (f". Weather for {b['location']}." if b["location"] else ".")}, reply]
    try:
        sky = weather(b["location"])
        queries = [f"{t} latest news" for t in topics]
        if b["location"] and not sky:
            queries.append(f"{b['location']} weather today")
        sources = []
        for ev in brain.gather(queries, min(8, 2 + len(topics)), 2500):
            if ev["type"] == "sources":
                sources = ev["sources"]
            elif ev["type"] == "tool":
                reply["tools"].append({"name": ev["name"], "args": ev["args"]})
        notes = "\n\n".join(f"[{i}] {s['title']}\nURL: {s['url']}\n{s['text']}" for i, s in enumerate(sources, 1))
        prompt = (f"Today is {nice_date}. Write the user's morning briefing.\n\n"
                  + (f"{sky}\n\n" if sky else "")
                  + f"Web results:\n\n{notes or '(none)'}\n\n---\n"
                  f"Format: start with a one-line greeting{' and the weather in one or two lines' if b['location'] else ''}. "
                  f"Then a '### ' heading for each topic ({', '.join(topics)}) with 2 to 4 bullet points: the most "
                  f"important recent stories, one or two sentences each, with the source number like [3]. Only use "
                  f"news from the last few days; if a topic has nothing recent, say so in one line. End with a "
                  f"'### Sources' list of the numbered sources you used as markdown links. Keep it skimmable.")
        st = settings.get()
        r = brain.client.chat(model=brain.model, messages=[brain.system_message(st), {"role": "user", "content": prompt}],
                              think=False, keep_alive="30m",
                              options={"num_ctx": brain.context_length, "temperature": 0.4})
        reply["content"] = r.message.content.strip()
    except Exception as e:
        reply["error"] = f"Couldn't write the briefing ({e})."
    chats.save(chat)
    s = _state()
    s.update(last_date=today.isoformat(), last_chat=chat["id"])
    write_json("briefing.json", s)
    return chat["id"]


def due():
    b = settings.get()["briefing"]
    if not b["enabled"] or running.is_set():
        return False
    now = datetime.datetime.now()
    hh, mm = (int(x) for x in b["time"].split(":"))
    return _state().get("last_date") != now.date().isoformat() and (now.hour, now.minute) >= (hh, mm)


def run(brain, lock):
    """Write the briefing now (waits for any answer in progress), then notify."""
    if running.is_set():
        return
    running.set()
    try:
        with lock:
            write(brain)
        notify("Your daily briefing is ready ☀️")
    finally:
        running.clear()


def scheduler(brain, lock):
    """Checks every 30 seconds whether today's briefing is due."""
    def loop():
        time.sleep(60)  # let the app finish starting first
        while True:
            try:
                if due():
                    run(brain, lock)
            except Exception as e:
                print("briefing:", e)
            time.sleep(30)
    threading.Thread(target=loop, daemon=True).start()
