"""The shared AI logic: talks to the Ollama model and runs tools. Used by both the window and the terminal."""
import datetime
import importlib
import json
import pkgutil
from pathlib import Path

import ollama

import tools

HERE = Path(__file__).parent
CONFIG = json.loads((HERE / "config.json").read_text())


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
        self.model = CONFIG["model"]
        self.tools = load_tools()
        self.reset()

    def reset(self):
        today = datetime.date.today().isoformat()
        self.messages = [{"role": "system", "content": f"{CONFIG['system_prompt']}\nToday's date is {today}."}]

    def status(self):
        """Is Ollama running, and is the model downloaded?"""
        try:
            names = [m.model for m in self.client.list().models]
        except Exception:
            return {"ok": False, "code": "no_ollama", "problem": "Ollama isn't running. Open the Ollama app, then reopen Local AI."}
        if not any(n == self.model or n.split(":")[0] == self.model and n.endswith(":latest") for n in names):
            return {"ok": False, "code": "no_model", "problem": f"The AI model ({self.model}) isn't downloaded yet."}
        return {"ok": True, "model": self.model, "tools": list(self.tools)}

    def web_context(self, text):
        """Always-search mode: search the web, read the top pages, and return them as context."""
        yield {"type": "tool", "name": "web_search", "args": {"query": text}}
        try:
            from ddgs import DDGS
            results = DDGS().text(text, max_results=5) or []
        except Exception as e:
            yield {"type": "context", "text": f"(Web search failed: {e})"}
            return
        parts = [f"- {r['title']} ({r['href']}): {r['body']}" for r in results]
        for r in results[:2]:
            yield {"type": "tool", "name": "fetch_page", "args": {"url": r["href"]}}
            try:
                page = self.tools["fetch_page"].run(r["href"])[:3000]
                parts.append(f"\nPage {r['href']}:\n{page}")
            except Exception:
                pass
        yield {"type": "context", "text": "\n".join(parts) or "(No web results found.)"}

    def pull(self):
        """Download the current model. Yields progress dicts."""
        try:
            for p in self.client.pull(self.model, stream=True):
                yield {"status": p.status, "completed": p.completed or 0, "total": p.total or 0}
            yield {"status": "done"}
        except Exception as e:
            yield {"status": "error", "error": str(e)}

    def installed_models(self):
        try:
            return sorted(m.model for m in self.client.list().models)
        except Exception:
            return []

    def ask(self, text, always_search=False):
        """Run one user turn. Yields events: {'type': 'tool'|'token'|'done'|'error', ...}."""
        content = text
        if always_search:
            for ev in self.web_context(text):
                if ev["type"] == "context":
                    content = (f"Web results for my question (today's date is in your instructions):\n{ev['text']}\n\n"
                               f"Using these results, answer and cite the URLs you used.\nMy question: {text}")
                else:
                    yield ev
        self.messages.append({"role": "user", "content": content})
        try:
            for _ in range(CONFIG["max_tool_rounds"]):
                content, calls = "", []
                stream = self.client.chat(
                    model=self.model,
                    messages=self.messages,
                    tools=[t.TOOL for t in self.tools.values()],
                    options={"num_ctx": CONFIG["context_length"]},
                    think=CONFIG.get("think", False),
                    stream=True,
                )
                for chunk in stream:
                    msg = chunk.message
                    if msg.content:
                        content += msg.content
                        yield {"type": "token", "text": msg.content}
                    if msg.tool_calls:
                        calls.extend(msg.tool_calls)
                self.messages.append({"role": "assistant", "content": content, "tool_calls": calls or None})
                if not calls:
                    yield {"type": "done"}
                    return
                for call in calls:
                    name, args = call.function.name, dict(call.function.arguments or {})
                    yield {"type": "tool", "name": name, "args": args}
                    try:
                        result = self.tools[name].run(**args)
                    except Exception as e:  # tell the model the tool failed
                        result = f"Error: {e}"
                    self.messages.append({"role": "tool", "content": str(result)[:8000], "tool_name": name})
            yield {"type": "error", "text": "Stopped after too many tool calls."}
        except Exception as e:
            yield {"type": "error", "text": str(e)}
