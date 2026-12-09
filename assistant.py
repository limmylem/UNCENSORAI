"""Terminal version. For the chat window, run app.py instead."""
from brain import Brain


def main():
    brain = Brain()
    s = brain.status()
    if not s["ok"]:
        print(s["problem"])
        return
    print(f"Local AI ({brain.model}) | tools: {', '.join(brain.tools)}")
    print("Commands: /reset  /model <name>  /exit\n")
    while True:
        try:
            user = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not user:
            continue
        if user == "/exit":
            break
        if user == "/reset":
            brain.reset()
            print("(conversation cleared)\n")
            continue
        if user.startswith("/model "):
            brain.set_model(user.split(maxsplit=1)[1])
            print(f"(now using {brain.model})\n")
            continue
        print("\nAI: ", end="", flush=True)
        for ev in brain.ask(user):
            if ev["type"] == "token":
                print(ev["text"], end="", flush=True)
            elif ev["type"] == "tool":
                print(f"\n  [{ev['name']}: {ev['args']}]\n", end="", flush=True)
            elif ev["type"] == "error":
                print(f"\n(error: {ev['text']})", end="")
        print("\n")


if __name__ == "__main__":
    main()
