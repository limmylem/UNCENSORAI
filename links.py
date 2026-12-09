"""Links pasted into a message: YouTube videos (their captions) and web articles (their full text) are read and
attached to the chat like a file, so the AI can summarise them and answer follow-up questions about them."""
import re

import requests

URL = re.compile(r"https?://[^\s<>\"')\]]+")
YOUTUBE = re.compile(r"(?:youtube\.com/(?:watch\?(?:[^ ]*&)?v=|shorts/|live/|embed/)|youtu\.be/)([\w-]{11})")
SKIP = re.compile(r"\.(png|jpe?g|gif|webp|mp4|mp3|zip|dmg|exe)(\?|$)", re.I)
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) "
                    "Version/17.0 Safari/605.1.15"}
MAX_CHARS = 400_000


class LinkError(Exception):
    pass


def find(text, limit=3):
    out = []
    for u in URL.findall(text):
        u = u.rstrip(".,;:!?")
        if u not in out and not SKIP.search(u):
            out.append(u)
    return out[:limit]


def _clock(seconds):
    s = int(seconds)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def youtube(url, video_id):
    """(title, text): the video's captions with a timestamp about every 30 seconds."""
    title, channel = "YouTube video", ""
    try:
        meta = requests.get("https://www.youtube.com/oembed", params={"url": url, "format": "json"}, timeout=10).json()
        title, channel = meta.get("title", title), meta.get("author_name", "")
    except Exception:
        pass
    try:
        from youtube_transcript_api import YouTubeTranscriptApi
        api = YouTubeTranscriptApi()
        try:
            snippets = api.fetch(video_id, languages=["en", "en-GB", "en-US"])
        except Exception:
            # no English captions: take whatever language there is (the AI can translate)
            listing = api.list(video_id)
            snippets = next(iter(listing)).fetch()
    except Exception as e:
        raise LinkError(f"Couldn't get captions for “{title}”: the video may have none, or YouTube refused "
                        f"({type(e).__name__}).")
    lines, cur, mark = [], [], None
    for s in snippets:
        if mark is None:
            mark = s.start
        cur.append(s.text.replace("\n", " "))
        if s.start - mark >= 30:
            lines.append(f"[{_clock(mark)}] " + " ".join(cur))
            cur, mark = [], None
    if cur:
        lines.append(f"[{_clock(mark or 0)}] " + " ".join(cur))
    head = f"YouTube video: {title}" + (f" (channel: {channel})" if channel else "") + f"\n{url}\nCaptions:\n\n"
    return title, head + "\n\n".join(lines)


def article(url):
    """(title, text): the readable text of a web page, keeping paragraphs and headings."""
    from bs4 import BeautifulSoup
    try:
        r = requests.get(url, timeout=20, headers=UA)
    except requests.RequestException:
        raise LinkError(f"Couldn't open {url}: the site didn't answer.")
    if r.status_code >= 400:
        raise LinkError(f"Couldn't open {url}: the site said {r.status_code}"
                        + (" (it may need a login)." if r.status_code in (401, 403) else "."))
    kind = r.headers.get("Content-Type", "html")
    if kind.startswith("text/plain") or kind.startswith("text/markdown"):
        return url.rsplit("/", 1)[-1] or url, f"Text file: {url}\n\n{r.text}"
    if "html" not in kind:
        raise LinkError(f"{url} isn't a web page.")
    soup = BeautifulSoup(r.text, "html.parser")
    title = (soup.title.string or "").strip() if soup.title and soup.title.string else url
    for tag in soup(["script", "style", "nav", "footer", "aside", "form", "noscript", "svg", "iframe"]):
        tag.decompose()
    root = soup.find("article") or soup.find("main") or soup.body or soup
    parts = []
    for el in root.find_all(["h1", "h2", "h3", "h4", "p", "li", "blockquote", "pre", "td"]):
        t = " ".join(el.get_text(" ").split())
        if len(t) > 1 and (el.name != "li" or len(t) > 20):
            parts.append(("## " if el.name in ("h1", "h2", "h3", "h4") else "") + t)
    text = "\n\n".join(dict.fromkeys(parts)) or " ".join(root.get_text(" ").split())
    if len(text) < 200:
        raise LinkError(f"Couldn't find readable text on {url} (it may need a login or JavaScript).")
    return title, f"Web page: {title}\n{url}\n\n{text}"


def read(url):
    """(name, text) for a link, ready to attach. Raises LinkError."""
    m = YOUTUBE.search(url)
    title, text = youtube(url, m.group(1)) if m else article(url)
    safe = re.sub(r'[\\/:*?"<>|]+', " ", title).strip()[:70] or "Link"
    return ("📺 " if m else "🔗 ") + safe + ".txt", text[:MAX_CHARS]
