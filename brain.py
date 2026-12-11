"""The shared AI logic: talks to the Ollama model, searches the web and runs tools.
Used by both the app window (app.py / desktop.py) and the terminal (assistant.py)."""
import datetime
import importlib
import itertools
import json
import os
import pkgutil
import queue
import re
import sys
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import ollama

import codehelp
import coderun
import docs
import files
import library
import macapps
import memory
import pictures
import settings
import tools

HERE = Path(__file__).parent
CONFIG = json.loads((HERE / "config.json").read_text())

KEEP_LOADED = "30m"  # keep the model in memory between messages so answers start quickly


def keep_alive():
    """How long the model stays in memory after an answer: 30 minutes, or always (Settings > Speed)."""
    return -1 if settings.get().get("keep_loaded") == "always" else KEEP_LOADED
SEARCH_HINT = ("When a question needs current or factual information you are unsure about, use the web_search "
               "tool, then fetch_page to read the most relevant results, and cite the URLs you used.")
VOICE_HINT = ("This is a spoken conversation: your reply will be read aloud. Answer in a few natural spoken "
              "sentences, like talking to a friend. No markdown, lists, tables, links or emoji.")
AGENT_HINT = ("You are in do-it-for-me mode: the user has given you a bigger job to complete on your own. First "
              "write a short numbered plan (2-6 steps). Then carry it out step by step with your tools: search the "
              "web several times from different angles, read the most useful pages, use run_python for any "
              "calculations or comparisons, and save_file when the user wants a document or spreadsheet (or when the "
              "result is a table or report worth keeping). Before each tool call, say in one short line which step "
              "you're on. Don't stop to ask questions: make sensible assumptions and state them. Finish with a "
              "clear final answer: the result, key numbers, any files you saved, and the sources you used.")
CODE_HINT = ("For calculations, statistics, dates or anything with numbers, and for analysing attached data files "
             "or making charts, use the run_python tool rather than working it out in your head.")

AGENT_ROUNDS = 20
MAC_TOOLS = {"add_reminder", "add_event", "my_calendar", "find_emails", "draft_email"}  # use the Mac's own apps
FACTS_SCHEMA = {"type": "object", "properties": {"facts": {"type": "array", "items": {"type": "string"}}},
                "required": ["facts"]}
PERSONAL = re.compile(r"\b(i|i'm|im|i've|i'd|i'll|my|mine|we|we're|our|me)\b", re.I)
PICTURE_SCHEMA = {
    "type": "object",
    "properties": {"prompt": {"type": "string"}, "shape": {"type": "string", "enum": ["square", "wide", "tall"]}},
    "required": ["prompt", "shape"],
}
PICTURE_REQUEST = re.compile(
    r"^\W*(?:(?:hey|ok|okay|please|now|can you|could you|will you|would you|i want you to|i'd like you to)[\s,]+)*"
    r"(?:draw(?!\s+(?:up|out|on|from|in|attention|conclusions?|the line|blood|a conclusion)\b)|paint|sketch|illustrate|(?:make|create|generate|design|render|produce|give)\s+(?:me\s+)?"
    r"(?:a|an|some|another|\d+)?\s*(?:\w+\s+)?(?:picture|image|photo|drawing|painting|illustration|logo|wallpaper"
    r"|portrait|poster|icon|artwork|sketch|cartoon)s?)\b", re.I)
EDIT_REQUEST = re.compile(
    r"\b(?:make (?:it|this|me|him|her|them|the \w+)|turn (?:it|this|me|him|her|them|the \w+)|change|convert|transform|"
    r"restyle|redraw|repaint|reimagine|stylis|styliz|edit|put (?:me|him|her|them|it))\b.*\b(?:into|like|look|style|"
    r"painting|cartoon|anime|sketch|watercolou?r|pixar|lego|comic|drawing|portrait|colou?r|background|sky|night|"
    r"winter|summer|snow|sunset|older|younger|vintage|black and white|3d|render|realistic|photo)", re.I)
EDIT_SCHEMA = {"type": "object", "properties": {"edit": {"type": "boolean"}, "instruction": {"type": "string"}},
               "required": ["edit", "instruction"]}
# words that may mean "change this photo" (the AI then decides whether it really does)
CHANGE_REQUEST = re.compile(
    r"\b(?:put|dress|add|remove|delete|erase|take (?:off|out|away)|replace|change|swap|turn|make|give|edit|"
    r"get rid of|move|wear|wearing|without|instead|colou?r|background|style|look like|now|fix|clean up|"
    r"restyle|redraw|repaint|transform|convert|older|younger|smil|hair|beard|glasses|hat|suit|outfit|clothes)", re.I)
QUERY_SCHEMA = {
    "type": "object",
    "properties": {"queries": {"type": "array", "items": {"type": "string"}}},
    "required": ["queries"],
}


def memory_gb():
    """This computer's memory (RAM) in GB, or 0 if it can't be read."""
    if os.name == "nt":
        import ctypes

        class MemoryStatus(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
        try:
            m = MemoryStatus(dwLength=ctypes.sizeof(MemoryStatus))
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return m.ullTotalPhys / 1024**3
        except Exception:
            return 0
    try:
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1024**3
    except (ValueError, OSError, AttributeError):
        return 0


def pick_model():
    """The best model in config.json's auto_models list that fits this computer's memory."""
    ram = memory_gb()
    best = CONFIG["auto_models"][0]
    for entry in CONFIG["auto_models"]:
        if ram >= entry["min_memory_gb"]:
            best = entry
    return best


def photo_shape(path):
    try:
        from PIL import Image
        w, h = Image.open(path).size
    except Exception:
        return "square"
    return "wide" if w > h * 1.2 else "tall" if h > w * 1.2 else "square"


def load_tools():
    registry = {}
    for m in pkgutil.iter_modules(tools.__path__):
        mod = importlib.import_module(f"tools.{m.name}")
        if hasattr(mod, "TOOL") and hasattr(mod, "run"):
            registry[mod.TOOL["function"]["name"]] = mod
    return registry


class Brain:
    def __init__(self):
        self.client = ollama.Client(host=CONFIG["ollama_host"])
        self.tools = load_tools()
        chosen = settings.get().get("model")  # picked in Settings > Models
        if chosen:
            self.set_model(chosen)
        elif CONFIG["model"] == "auto":
            self.set_model(pick_model()["model"])
        else:
            self.set_model(CONFIG["model"])

    # ---------- setup ----------
    def set_model(self, name):
        self.model = name
        entry = next((e for e in CONFIG.get("catalog", []) + CONFIG["auto_models"] if e["model"] == name), None)
        self.context_length = entry["context_length"] if entry else CONFIG["context_length"]
        self.size_gb = entry["size_gb"] if entry else None
        # can this model look at pictures itself? (Qwen3.5 can; older models use the separate picture model)
        self.vision = bool(entry.get("vision")) if entry else ("qwen3.5" in name or "-vl" in name)

    def system_message(self, st, persona=None, project=None, code=False, voice=False, summary=None, agent=False, extra=None):
        """Instructions for the model: personality (or persona) + answer length + project + memory + date."""
        if persona:
            parts = [settings.BASE_RULES, persona["prompt"], SEARCH_HINT]
        else:
            parts = [st["system_prompt"] or CONFIG["system_prompt"]]
        parts.append(VOICE_HINT if voice else settings.LENGTHS[st["answer_length"]])
        if code:
            parts.append(CODE_HINT)
        if agent:
            parts.append(AGENT_HINT)
        if extra:
            parts.append(extra)
        if project:
            p = f"This chat is part of the user's project \"{project['name']}\"."
            if project.get("instructions"):
                p += f" Project instructions (follow them):\n{project['instructions']}"
            if project.get("files"):
                p += "\nProject files available to you: " + ", ".join(f["name"] for f in project["files"]) + "."
            parts.append(p)
        if st["use_memory"]:
            facts = memory.all_items()
            if facts:
                parts.append("Things the user has asked you to remember (in their words; \"I\" and \"my\" mean the "
                             "user). Use them naturally when relevant; don't recite them:\n" + "\n".join(f"- {m['text']}" for m in facts))
        now = datetime.datetime.now()
        parts.append(f"Today is {now.strftime('%A %d %B %Y')} and the time is {now.strftime('%H:%M')}.")
        if summary:
            parts.append("Summary of the earlier part of this conversation (older messages aren't shown):\n" + summary)
        return {"role": "system", "content": "\n\n".join(parts)}

    def status(self):
        """Is Ollama running, and is the model downloaded?"""
        try:
            names = [m.model for m in self.client.list().models]
        except Exception:
            return {"ok": False, "code": "no_ollama",
                    "problem": "Ollama isn't running. Open the Ollama app, then reopen Local AI."}
        if self.model not in names and f"{self.model}:latest" not in names:
            size = f" (about {self.size_gb} GB)" if self.size_gb else ""
            return {"ok": False, "code": "no_model", "model": self.model,
                    "problem": f"Downloading the AI model{size}. This happens once."}
        return {"ok": True, "model": self.model, "tools": list(self.tools), "memory_gb": round(memory_gb())}

    def pull(self, name=None):
        """Download a model (the current one by default). Yields progress dicts."""
        try:
            for p in self.client.pull(name or self.model, stream=True):
                yield {"status": p.status, "completed": p.completed or 0, "total": p.total or 0}
            yield {"status": "done"}
        except Exception as e:
            msg = str(e)
            if "newer version" in msg.lower() or "412" in msg:
                msg = "This model needs a newer Ollama. Download the latest from ollama.com, install it, then reopen Local AI"
            yield {"status": "error", "error": msg}

    def ensure_model(self, name, size_gb):
        """Download a model if it's missing. Yields 'stage' events with progress."""
        try:
            names = [m.model for m in self.client.list().models]
        except Exception:
            names = []
        if name in names:
            return
        yield {"type": "stage", "text": f"Downloading the picture model (about {size_gb} GB, once)…"}
        last = -1
        for p in self.client.pull(name, stream=True):
            if p.total:
                pct = int(100 * (p.completed or 0) / p.total)
                if pct != last:
                    last = pct
                    yield {"type": "stage", "text": f"Downloading the picture model… {pct}% of {p.total / 1e9:.1f} GB (once)"}

    def chat_stream(self, model, messages, tools, options, think, use_tools):
        """Start a streamed answer. Some models can't use tools or 'think': if Ollama says so, try without.
        Returns (stream, think, use_tools) as actually used."""
        for _ in range(3):
            try:
                stream = self.client.chat(model=model, messages=messages, tools=tools if use_tools else None,
                                          options=options, think=think, keep_alive=keep_alive(), stream=True)
                first = next(stream, None)
                return itertools.chain([first] if first is not None else [], stream), think, use_tools
            except ollama.ResponseError as e:
                msg = str(e).lower()
                if "support tools" in msg and use_tools:
                    use_tools = False
                elif "support thinking" in msg and think:
                    think = False
                else:
                    raise
        raise RuntimeError("The model couldn't answer.")

    @staticmethod
    def shrink_tool_results(messages, context_length):
        """In long do-it-for-me jobs, shorten the oldest tool results so everything still fits in memory."""
        limit = context_length * 3 * 0.7
        tool_msgs = [m for m in messages if m["role"] == "tool"]
        for m in tool_msgs[:-2]:  # always keep the latest two in full
            if sum(len(x.get("content") or "") for x in messages) <= limit:
                break
            if len(m["content"]) > 700:
                m["content"] = m["content"][:600] + " …(shortened: you read this earlier)"

    def rewrite(self, text, action, lang):
        """Stream a rewritten version of the user's text (for 'Fix my writing')."""
        import writer
        stream = self.client.chat(model=self.model, stream=True, think=False, keep_alive=keep_alive(),
                                  options={"num_ctx": self.context_length, "temperature": 0.3},
                                  messages=[{"role": "system", "content": writer.prompt(action, lang)},
                                            {"role": "user", "content": text}])
        for chunk in stream:
            if chunk.message.content:
                yield chunk.message.content

    # ---------- long chats and learning ----------
    def fit_history(self, history, summary, context_length):
        """The recent messages that fit, plus a summary of older ones (made, or updated, when needed).
        Yields a 'summary' event when the summary changes. Returns (recent_turns, summary_text)."""
        budget = int(context_length * 3 * 0.22)
        covered = summary["upto"] if summary and summary.get("upto", 0) <= len(history) else 0
        text = summary["text"] if covered else ""
        sizes = [len(t.get("content") or "") for t in history]
        if sum(sizes[covered:]) <= budget:
            return history[covered:], text
        keep, used = len(history), 0  # keep about half the budget, so this isn't needed again for a while
        while keep > covered and used + sizes[keep - 1] <= budget // 2:
            keep -= 1
            used += sizes[keep]
        keep = max(keep, min(len(history), covered + 1))
        yield {"type": "stage", "text": "Catching up on this long chat…"}
        lines, room = [], int(context_length * 3 * 0.6)
        for t in history[covered:keep]:
            line = ("User: " if t["role"] == "user" else "You: ") + (t.get("content") or "")[:2500]
            room -= len(line)
            if room < 0:
                break
            lines.append(line)
        try:
            r = self.client.chat(model=self.model, think=False, keep_alive=keep_alive(),
                                 options={"num_ctx": context_length, "temperature": 0.2},
                                 messages=[{"role": "user", "content": (
                                     "Summarise this conversation for your own memory, so you can carry on it later "
                                     "without the full text. Keep: what the user wants, key facts, names, numbers, "
                                     "decisions, things you promised or produced, and anything still open. Up to 250 "
                                     "words, plain bullet points.\n\n"
                                     + (f"Summary of even earlier messages:\n{text}\n\n" if text else "")
                                     + "Conversation:\n" + "\n\n".join(lines))}])
            text = r.message.content.strip()
            yield {"type": "summary", "upto": keep, "text": text}
        except Exception as e:
            print("summary failed:", e)
        return history[keep:], text

    def learn(self, user_text):
        """Facts worth remembering that the user said about themselves (for 'learn about me automatically')."""
        known = "\n".join("- " + m["text"] for m in memory.all_items()) or "(nothing yet)"
        r = self.client.chat(
            model=self.model, think=False, keep_alive=keep_alive(), format=FACTS_SCHEMA,
            options={"num_ctx": 4096, "temperature": 0.1},
            messages=[{"role": "system", "content": (
                "You decide what to remember about the user. From their message, list lasting personal facts "
                "they state about themselves that would help in future chats: name, where they live, job, "
                "family, pets, car, health, preferences, likes and dislikes, ongoing projects, important dates. "
                "Write each as a short sentence starting with 'I' or 'My' (from the user's point of view). Skip "
                "questions, one-off requests, temporary situations, opinions about the topic being discussed, "
                "and anything already known. Usually there is nothing: return an empty list.\n\nAlready known:\n"
                + known)}, {"role": "user", "content": user_text[:3000]}])
        facts = json.loads(r.message.content).get("facts", [])
        return [f for f in facts if isinstance(f, str) and 6 < len(f) < 200][:3]

    # ---------- pictures ----------
    def edit_source(self, history, attachments, project=None):
        """The photo a change request is about, as base64: a picture attached to this message, or else the most
        recent picture in the last few messages (one the user attached, or one the AI made or changed).
        Returns (data, attached_now)."""
        earlier = {f["id"] for t in history for f in t.get("attachments", [])}
        earlier |= {f["id"] for f in (project or {}).get("files", [])}
        now = [f for f in attachments or [] if f.get("kind") == "image" and f["id"] not in earlier]
        for f in reversed(now):
            item = files.load(f["id"])
            if item and item.get("data"):
                return item["data"], True
        for t in list(reversed(history))[:4]:
            if t["role"] == "assistant":
                ids = [p["id"] for p in t.get("pictures") or []]
            else:
                ids = [f["id"] for f in t.get("attachments", []) if f.get("kind") == "image"]
            for fid in reversed(ids):
                item = files.load(fid)
                if item and item.get("data"):
                    return item["data"], False
        return None, False

    def edit_instruction(self, text, history, image):
        """Is the user asking to change the photo? If so, a clear editing instruction for the photo-editing model;
        if they're only asking about it, None."""
        r = self.client.chat(
            model=self.model, format=EDIT_SCHEMA, think=False, keep_alive=keep_alive(),
            options={"num_ctx": 4096, "temperature": 0.3},
            messages=[{"role": "system", "content": (
                "The user has a photo (attached) and has written a message. Decide whether they want the photo "
                "itself changed (edit: true), e.g. 'put him in a suit and tie', 'make the sky pink', 'remove the "
                "person on the left', 'make it look like a painting', 'now make the tie red'; or whether they are "
                "asking about it or want something else (edit: false), e.g. 'what breed is this dog?', 'make a "
                "caption for this', 'make this email shorter'.\n"
                "If edit is true, write instruction: one clear English instruction for a photo-editing AI (10-60 "
                "words) saying exactly what to change, with specific details (colours, clothes, style). Refer to "
                "people as 'the man', 'the woman', 'the person on the left' and so on. Unless the user wants them "
                "changed, end with: 'Keep the person's face, identity, expression, pose, lighting and the "
                "background unchanged.' Keep every detail the user gave and don't soften or censor anything.")},
                *[{"role": t["role"], "content": t["content"][:600]} for t in history[-4:] if t.get("content")],
                {"role": "user", "content": text, **({"images": [image]} if self.vision else {})}])
        data = json.loads(r.message.content)
        return (data.get("instruction") or text).strip() if data.get("edit") else None

    def picture_prompt(self, text, history, image=None):
        """Turn a request like 'draw a fox in the snow' into a detailed prompt for the image model."""
        before = next((t.get("picture_prompt") for t in reversed(history) if t.get("picture_prompt")), None)
        r = self.client.chat(
            model=self.model, format=PICTURE_SCHEMA, think=False, keep_alive=keep_alive(),
            options={"num_ctx": 4096, "temperature": 0.7},
            messages=[{"role": "system", "content": (
                "You write prompts for an image generator. Turn the user's request into one detailed English "
                "prompt of 40-80 words: subject, setting, style (photo, painting, anime, 3D render…), lighting, "
                "colours and composition. Keep every detail the user gave and don't soften or censor anything. "
                "Put words that must appear in the picture in quotes. shape: wide for landscapes, scenes and "
                "wallpapers; tall for portraits, people standing, posters and phone wallpapers; otherwise square."
                + (f" The previous picture's prompt was: {before}. If the user is asking for a change to it, "
                   f"keep everything else the same." if before and not image else "")
                + (" The user attached a photo to change: describe what the FINAL picture should look like "
                   "(the people, objects and layout of their photo, with their change applied). Pick the shape "
                   "that matches the photo." if image else ""))},
                {"role": "user", "content": text, **({"images": [image]} if image else {})}])
        data = json.loads(r.message.content)
        return data["prompt"].strip() or text, data.get("shape", "square")

    def make_picture(self, prompt, shape, image=None):
        """Make the picture (unloading the chat model first so both fit in memory). Yields events, then returns
        a result dict for the chat history."""
        if not pictures.supported():
            yield {"type": "error", "text": "Making pictures needs a Mac with Apple silicon (M1 or newer)."}
            return None
        yield {"type": "tool", "name": "make_picture", "args": {"prompt": prompt}}
        try:
            self.client.generate(model=self.model, prompt="", keep_alive=0)  # free the memory
        except Exception:
            pass
        out = files.DIR / f"picture-{uuid.uuid4().hex[:8]}.png"
        files.DIR.mkdir(parents=True, exist_ok=True)
        source = None
        if image:  # the photo being restyled, as a file mflux can read
            import base64
            source = files.DIR / f"source-{uuid.uuid4().hex[:8]}.png"
            source.write_bytes(base64.b64decode(image))
            shape = photo_shape(source)
        q, result = queue.Queue(), {}

        def work():
            try:
                if source:
                    try:
                        result["seed"] = pictures.edit(prompt, source, out, lambda t: q.put(t))
                    except pictures.PictureError as e:
                        if "Stopped" in str(e):
                            raise
                        print("photo edit failed, using the picture model instead:", e)
                        q.put("Trying another way…")
                        result["seed"] = pictures.make(prompt, shape, out, lambda t: q.put(t), image=source)
                else:
                    result["seed"] = pictures.make(prompt, shape, out, lambda t: q.put(t))
            except Exception as e:
                result["error"] = str(e)
            q.put(None)
        threading.Thread(target=work, daemon=True).start()
        while (msg := q.get()) is not None:
            yield {"type": "stage", "text": msg}
        if source:
            source.unlink(missing_ok=True)
        if "error" in result:
            yield {"type": "error", "text": result["error"]}
            return None
        data = out.read_bytes()
        out.unlink(missing_ok=True)
        name = (re.sub(r"[^\w\- ]+", "", prompt)[:50].strip() or "Picture") + ".png"
        item = files.save(name, data, read_text=False)
        saved = docs.save_bytes(f"Pictures/{name}", data)
        pic = {"id": item["id"], "prompt": prompt, "path": str(saved), "shape": shape, "edit": bool(image)}
        yield {"type": "picture", **pic}
        return pic

    # ---------- My files ----------
    def ensure_embedder(self):
        """The small model that indexes and searches the user's folders (downloaded once, ~300 MB)."""
        name = CONFIG["embedding_model"]["model"]
        if name not in self.installed_models() and f"{name}:latest" not in self.installed_models():
            for _ in self.client.pull(name, stream=True):
                pass
        return name

    def index_folder(self, folder_id):
        library.status[folder_id] = {"state": "indexing", "message": "Getting the search model ready (300 MB, once)…"}
        try:
            name = self.ensure_embedder()
        except Exception as e:
            library.status[folder_id] = {"state": "error", "message": f"Couldn't download the search model ({e})"}
            return
        library.index_folder(self.client, name, folder_id)

    def search_files(self, query):
        if not any(f.get("chunks") for f in library.folders()):
            return []
        return library.search(self.client, self.ensure_embedder(), query)

    @staticmethod
    def files_prompt(text, hits):
        if not hits:
            notes = "(Nothing relevant was found in the user's files.)"
        else:
            notes = "\n\n".join(f"[{i}] {Path(h['file']).name}" + (f" (page {h['page']})" if h.get("page") else "")
                                 + f", in {h['folder']}\n{h['text']}" for i, h in enumerate(hits, 1))
        return (f"Passages from the user's own files:\n\n{notes}\n\n---\nAnswer using these passages. Say which file "
                f"(and page) each fact comes from, like [1]. If they don't contain the answer, say so plainly.\n\n"
                f"Question: {text}")

    @staticmethod
    def found_event(hits):
        seen, out = set(), []
        for h in hits:
            if h["file"] not in seen:
                seen.add(h["file"])
                out.append({"path": h["file"], "name": Path(h["file"]).name, "page": h.get("page")})
        return {"type": "found", "files": out}

    def warm_up(self):
        """Load the model into memory in the background, so the first answer starts quickly."""
        try:
            self.client.generate(model=self.model, prompt="", keep_alive=keep_alive())
        except Exception:
            pass

    def installed_models(self, sizes=False):
        try:
            models = self.client.list().models
        except Exception:
            return []
        if sizes:
            return sorted(({"name": m.model, "gb": round((m.size or 0) / 1e9, 1)} for m in models), key=lambda m: m["name"])
        return sorted(m.model for m in models)

    def delete_model(self, name):
        if name == self.model:
            raise ValueError("That's the model in use.")
        self.client.delete(name)

    # ---------- web research ----------
    def plan_queries(self, text):
        """Ask the model for several different web searches that together answer the question."""
        today = datetime.date.today().isoformat()
        try:
            r = self.client.chat(
                model=self.model,
                messages=[
                    {"role": "system", "content": (
                        "You plan web research. Write 4 short, different web search queries that together "
                        "cover the user's question from different angles (background, specifics, latest news, "
                        f"opinions or comparisons). Today is {today}. Reply only with JSON: {{\"queries\": [...]}}")},
                    {"role": "user", "content": text},
                ],
                format=QUERY_SCHEMA, think=False, options={"num_ctx": 4096, "temperature": 0.3},
            )
            queries = [q.strip() for q in json.loads(r.message.content)["queries"] if q.strip()]
        except Exception:
            queries = []
        return ([text] + [q for q in queries if q.lower() != text.lower()])[:5]

    def gather(self, queries, n_pages, chars_per_page):
        """Search for every query, then read the best pages. Yields tool events, then a 'sources' event."""
        from ddgs import DDGS

        result_lists = []
        for q in queries:
            yield {"type": "tool", "name": "web_search", "args": {"query": q}}
            try:
                result_lists.append(DDGS().text(q, max_results=6) or [])
            except Exception:
                result_lists.append([])

        # take results round-robin across searches, so each angle gets represented
        picked, seen = [], set()
        for i in range(6):
            for results in result_lists:
                if i < len(results) and results[i]["href"] not in seen:
                    seen.add(results[i]["href"])
                    picked.append(results[i])
        if not picked:
            yield {"type": "sources", "sources": []}
            return

        to_read = picked[:n_pages]
        for r in to_read:
            yield {"type": "tool", "name": "fetch_page", "args": {"url": r["href"]}}

        def read(r):
            try:
                return self.tools["fetch_page"].run(r["href"])[:chars_per_page]
            except Exception:
                return ""

        with ThreadPoolExecutor(max_workers=8) as pool:
            texts = list(pool.map(read, to_read))
        sources = [{"title": r["title"], "url": r["href"], "text": t or r["body"]} for r, t in zip(to_read, texts)]
        # snippets from the results we didn't open
        sources += [{"title": r["title"], "url": r["href"], "text": r["body"]} for r in picked[n_pages:n_pages + 6]]
        yield {"type": "sources", "sources": sources}

    def web_prompt(self, text, sources, deep):
        notes = "\n\n".join(f"[{i}] {s['title']}\nURL: {s['url']}\n{s['text']}" for i, s in enumerate(sources, 1))
        if not notes:
            notes = "(The web search returned nothing. Answer from your own knowledge and say so.)"
        if deep:
            how = ("Write a thorough, in-depth report that fully answers the question. Start with a short direct "
                   "answer, then use ## headings for each part, with specifics, numbers, examples and explanations. "
                   "Use a table where comparing things helps. Point out where sources disagree or are uncertain. "
                   "Cite sources inline like [1] or [2][4]. End with a 'Sources' list of the numbered titles and URLs you used.")
        else:
            how = ("Answer the question fully using these sources, with specifics. Cite sources inline like [1]. "
                   "End with a short 'Sources' list of the URLs you used.")
        return f"Web research notes:\n\n{notes}\n\n---\n{how}\n\nQuestion: {text}"

    # ---------- chatting ----------
    def run_code(self, code, attachments, approve):
        """Show the code, wait for the user to click Run or Skip, run it, and report back."""
        rid = uuid.uuid4().hex[:12]
        yield {"type": "approve", "id": rid, "code": code}
        if not code.strip() or not approve(rid):
            yield {"type": "code_result", "id": rid, "ran": False, "output": "", "images": []}
            return "The user chose not to run this code. Answer without running code, or ask what they'd prefer."
        yield {"type": "stage", "text": "Running the code…"}
        r = coderun.run(code, attachments)
        yield {"type": "code_result", "id": rid, "ran": True, "ok": r["ok"], "output": r["output"], "images": r["images"]}
        charts = f"\n{len(r['images'])} chart(s) were created and are shown to the user." if r["images"] else ""
        return (r["output"] or "(The code printed nothing.)") + charts

    def code_tool(self, base, name, args, approve):
        """The coding helper's tools. Changes are shown to the user and only saved if they click Apply."""
        try:
            if name in ("list_files", "read_file", "search_code"):
                yield {"type": "tool", "name": name, "args": {k: str(v)[:200] for k, v in args.items()}}
                if name == "list_files":
                    return codehelp.list_files(base, args.get("folder", ""))
                if name == "read_file":
                    return codehelp.read_file(base, args.get("path", ""), args.get("start_line", 1))
                return codehelp.search_code(base, args.get("text", ""))
            change = codehelp.propose(base, name, args)
        except codehelp.CodeError as e:
            return f"Error: {e}"
        except Exception as e:
            return f"Error: {e}"
        rid = uuid.uuid4().hex[:12]
        yield {"type": "change", "id": rid, "path": change["path"], "diff": change["diff"], "new": change["new"],
               "reason": change["reason"]}
        if not approve(rid):
            yield {"type": "change_result", "id": rid, "applied": False}
            return "The user skipped this change. Don't make it again; ask what they'd prefer if it matters."
        try:
            cid = codehelp.apply(base, change)
        except Exception as e:
            yield {"type": "change_result", "id": rid, "applied": False, "error": str(e)}
            return f"Couldn't save the change: {e}"
        yield {"type": "change_result", "id": rid, "applied": True, "undo": cid}
        return f"Saved {change['path']}."

    def ask(self, history, text, mode="auto", think=False, attachments=None, persona=None, project=None,
            approve=None, voice=False, summary=None):
        """Run one user turn. history: earlier turns of this chat, as [{'role', 'content'}, ...].
        mode: 'auto' (the model decides when to search), 'web' (quick search first)
        or 'research' (several searches, many pages, long report). Yields events for the window:
        stage, tool, thinking, token, done, error, approve, code_result.
        attachments: files in this chat (and its project) [{'id', 'name'}].
        persona / project: dicts from settings / projects. approve(request_id) -> bool asks the user
        whether to run code; without it the AI isn't offered code running."""
        st = settings.get()
        allow_code = bool(approve) and st["allow_code"]
        content, use_tools = text, True
        model, context_length = self.model, self.context_length
        images = files.images_for(attachments or [])
        if images and not self.vision:  # this model can't see pictures: use the separate picture model
            vm = CONFIG["vision_model"]
            model, context_length, think = vm["model"], vm["context_length"], False
            try:
                yield from self.ensure_model(model, vm["size_gb"])
            except Exception as e:
                hint = " Ollama may need updating: download the latest from ollama.com." if "newer" in str(e).lower() or "412" in str(e) else ""
                yield {"type": "error", "text": f"Couldn't download the picture model ({e}).{hint}"}
                return
        have_files = any(f.get("chunks") for f in library.folders())
        tool_list = [t.TOOL for n, t in self.tools.items()
                     if (n != "remember" or st["use_memory"]) and (n != "run_python" or allow_code)
                     and (n != "search_my_files" or have_files) and (n not in MAC_TOOLS or sys.platform == "darwin")
                     and (n != "make_picture" or pictures.supported())]
        code_base, code_hint = None, None
        if mode == "code":  # coding helper: look at and change files in the chosen code folder
            try:
                code_base = codehelp.root(st.get("code_folder"))
            except codehelp.CodeError as e:
                yield {"type": "error", "text": str(e)}
                return
            if not approve:
                yield {"type": "error", "text": "The coding helper only works in the chat window."}
                return
            code_hint = codehelp.HINT.format(name=code_base.name)
            tool_list = codehelp.TOOLS + [t for t in tool_list if t["function"]["name"] in ("web_search", "fetch_page")]

        # "remember that …": save it straight away (small models don't always call the tool)
        fact = memory.explicit_request(text) if st["use_memory"] else None
        if fact and memory.add(fact):
            yield {"type": "tool", "name": "remember", "args": {"fact": fact}}
            tool_list = [t for t in tool_list if t["function"]["name"] != "remember"]
        pictures_ok = mode not in ("files", "code", "check")
        source, fresh = self.edit_source(history, attachments, project) if pictures_ok else (None, False)
        new_picture = pictures_ok and PICTURE_REQUEST.search(text) and not fresh
        if source and not new_picture and CHANGE_REQUEST.search(text):
            # a photo to change ("put him in a suit and tie"), or a change to the last picture ("make the tie red")
            yield {"type": "stage", "text": "Looking at your photo…"}
            try:
                instruction = self.edit_instruction(text, history, source)
            except Exception as e:
                print("edit instruction:", e)
                instruction = text if EDIT_REQUEST.search(text) else None
            if instruction:
                pic = yield from self.make_picture(instruction, "square", source)
                if pic:
                    yield {"type": "token", "text": "🎨 Here's your changed photo. Ask for more changes (e.g. \"now make "
                                                    "the tie red\"), or click ↻ Regenerate for another version."}
                yield {"type": "done"}
                return
        if new_picture:
            try:
                yield {"type": "stage", "text": "Planning the picture…"}
                prompt, shape = self.picture_prompt(text, history)
            except Exception:
                prompt, shape = text, "square"
            pic = yield from self.make_picture(prompt, shape)
            if pic:
                yield {"type": "token", "text": "🎨 Here's your picture. Ask me for changes, or click ↻ Regenerate "
                                                "for another version."}
            yield {"type": "done"}
            return
        try:
            if mode == "check":
                previous = next((t.get("content") for t in reversed(history) if t["role"] == "assistant"
                                 and t.get("content")), "")
                question = next((t.get("content") for t in reversed(history) if t["role"] == "user"), "")
                yield {"type": "stage", "text": "Working out what to check…"}
                queries = self.plan_queries(f"Find sources to fact-check this answer to '{question[:300]}':\n"
                                            f"{previous[:2000]}")[:4]
                sources = []
                for ev in self.gather(queries, 5, 2500):
                    if ev["type"] == "sources":
                        sources = ev["sources"]
                    else:
                        yield ev
                yield {"type": "stage", "text": "Checking the facts…"}
                notes = "\n\n".join(f"[{i}] {x['title']}\nURL: {x['url']}\n{x['text']}" for i, x in enumerate(sources, 1))
                content, use_tools = (
                    f"Fact-check your previous answer against these fresh web results.\n\nThe question was: "
                    f"{question}\n\nYour previous answer:\n{previous}\n\nWeb results:\n\n{notes or '(none found)'}"
                    f"\n\n---\nStart with one verdict line: '✅ Looks right', '⚠️ Mostly right, with corrections' or "
                    f"'❌ Some of it was wrong'. Then list each important fact you checked: confirmed or corrected, "
                    f"with the source number like [2]. If anything was wrong, finish with a short corrected answer. "
                    f"Say plainly when the sources don't cover something. End with the sources as markdown links."), False
            if mode == "files":
                yield {"type": "tool", "name": "search_my_files", "args": {"query": text}}
                hits = self.search_files(text)
                yield self.found_event(hits)
                yield {"type": "stage", "text": "Writing the answer…"}
                content, use_tools = self.files_prompt(text, hits), False
            if mode in ("web", "research"):
                deep = mode == "research"
                if deep:
                    yield {"type": "stage", "text": "Planning searches…"}
                    queries = self.plan_queries(text)
                    big = self.context_length >= 16384
                    n_pages, chars = (8, 3500) if big else (5, 2500)
                    if attachments:  # leave room for the files
                        n_pages, chars = min(n_pages, 5), min(chars, 2500)
                else:
                    queries, n_pages, chars = [text], 3, 3000
                sources = []
                for ev in self.gather(queries, n_pages, chars):
                    if ev["type"] == "sources":
                        sources = ev["sources"]
                    else:
                        yield ev
                yield {"type": "stage", "text": "Writing the report…" if deep else "Writing the answer…"}
                content, use_tools = self.web_prompt(text, sources, deep), False
        except Exception as e:
            what = "Searching your files" if mode == "files" else "Web search"
            yield {"type": "error", "text": f"{what} failed ({e}). Answering without it."}

        if attachments:
            budget = int(context_length * 3 * (0.35 if content != text else 0.55))  # ~3 characters per token
            yield {"type": "stage", "text": "Reading your files…"}
            block = files.context_for(attachments, text, budget)
            if block:
                content = (f"The user has attached these files. Use them to answer, and say which page or part "
                           f"you're drawing on when it helps.\n\n{block}\n\n---\n{content}")

        recent, summary_text = yield from self.fit_history(history, summary, context_length)
        agent = mode in ("agent", "code") and use_tools and not images
        messages = [self.system_message(st, persona, project, allow_code and use_tools and not images and not code_base,
                                        voice, summary_text, mode == "agent" and agent, code_hint)]
        messages += [{"role": t["role"], "content": t["content"]} for t in recent if t.get("content")]
        if images:
            content = (f"(The user has shared {len(images)} picture{'s' if len(images) > 1 else ''} in this chat, "
                       f"attached to this message.)\n\n{content}")
            messages.append({"role": "user", "content": content, "images": images})
        else:
            messages.append({"role": "user", "content": content})
        try:
            for step in range(AGENT_ROUNDS if agent else CONFIG["max_tool_rounds"]):
                if agent:
                    self.shrink_tool_results(messages, context_length)
                answer, calls = "", []
                stream, think, use_tools = self.chat_stream(
                    model, messages, tool_list if use_tools and (not images or code_base) else None,
                    {"num_ctx": context_length, "temperature": st["temperature"]}, think, use_tools)
                for chunk in stream:
                    if getattr(chunk, "done", False) and getattr(chunk, "eval_count", None):
                        yield {"type": "stats", "tokens": chunk.eval_count,
                               "seconds": round((chunk.eval_duration or 0) / 1e9, 2),
                               "total": round((chunk.total_duration or 0) / 1e9, 1)}
                    msg = chunk.message
                    if getattr(msg, "thinking", None):
                        yield {"type": "thinking", "text": msg.thinking}
                    if msg.content:
                        answer += msg.content
                        yield {"type": "token", "text": msg.content}
                    if msg.tool_calls:
                        calls.extend(msg.tool_calls)
                messages.append({"role": "assistant", "content": answer, "tool_calls": calls or None})
                if agent and calls and answer.strip():
                    yield {"type": "step", "text": answer.strip().splitlines()[-1][:200]}
                if not calls:
                    yield {"type": "done"}
                    return
                for call in calls:
                    name, args = call.function.name, dict(call.function.arguments or {})
                    if name in codehelp.NAMES and code_base:
                        result = yield from self.code_tool(code_base, name, args, approve)
                        messages.append({"role": "tool", "content": str(result)[:12000], "tool_name": name})
                        continue
                    if name == "run_python":
                        result = yield from self.run_code(args.get("code", ""), attachments, approve)
                        messages.append({"role": "tool", "content": result, "tool_name": name})
                        continue
                    if name == "search_my_files":
                        yield {"type": "tool", "name": name, "args": args}
                        try:
                            hits = self.search_files(args.get("query", text))
                            yield self.found_event(hits)
                            result = self.files_prompt(args.get("query", text), hits)
                        except Exception as e:
                            result = f"Error searching files: {e}"
                        messages.append({"role": "tool", "content": result, "tool_name": name})
                        continue
                    if name == "make_picture":
                        pic = yield from self.make_picture(args.get("prompt") or text, args.get("shape", "square"))
                        result = ("The picture was made and is shown to the user above your reply. Reply in one "
                                  "short sentence; don't describe it at length." if pic else "Making the picture failed.")
                        messages.append({"role": "tool", "content": result, "tool_name": name})
                        continue
                    if name in ("add_reminder", "add_event", "draft_email"):
                        yield {"type": "tool", "name": name, "args": args}
                        try:
                            if name == "add_reminder":
                                card = macapps.add_reminder(args.get("title", "Reminder"), args.get("due"),
                                                            args.get("notes", ""), args.get("list", ""))
                            elif name == "draft_email":
                                card = macapps.draft_email(args.get("to", ""), args.get("subject", ""),
                                                           args.get("body", ""), args.get("reply_to", ""))
                            else:
                                card = macapps.add_event(args.get("title", "Event"), args.get("start"), args.get("end"),
                                                         args.get("location", ""), args.get("notes", ""),
                                                         args.get("calendar", ""))
                            yield {"type": "added", **card}
                            result = f"Done: added to {card['where']}" + (f" for {card['when']}" if card["when"] else "") + "."
                        except Exception as e:
                            result = f"Couldn't add it: {e}"
                            yield {"type": "note", "text": str(e)}
                        messages.append({"role": "tool", "content": result, "tool_name": name})
                        continue
                    if name == "save_file":
                        yield {"type": "tool", "name": name, "args": {"filename": args.get("filename", "")}}
                        try:
                            path = docs.save(args.get("filename", "Document.docx"), args.get("content", ""))
                            yield {"type": "saved", "path": str(path), "name": path.name}
                            result = f"Saved as {path.name} in Downloads/Local AI. The user can open it from the chat."
                        except Exception as e:
                            result = f"Couldn't save the file: {e}"
                        messages.append({"role": "tool", "content": result, "tool_name": name})
                        continue
                    yield {"type": "tool", "name": name, "args": args}
                    try:
                        result = self.tools[name].run(**args)
                    except Exception as e:  # tell the model the tool failed
                        result = f"Error: {e}"
                    messages.append({"role": "tool", "content": str(result)[:8000], "tool_name": name})
            yield {"type": "error", "text": "Stopped after too many tool calls."}
        except Exception as e:
            yield {"type": "error", "text": str(e)}
