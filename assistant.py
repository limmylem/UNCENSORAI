"""Terminal version. For the chat window, run app.py instead."""
from brain import Brain


def main():
    brain = Brain()
    s = brain.status()
    if not s["ok"]:
        print(s["problem"], f"\nRun: ollama pull {brain.model}")
        return
    print(f"Local AI ({brain.model}) | tools: {', '.join(brain.tools)}")
    print("Commands: /reset  /model <name>  /research <question>  /exit\n")
    history = []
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
            history = []
            print("(conversation cleared)\n")
            continue
        if user.startswith("/model "):
            brain.set_model(user.split(maxsplit=1)[1])
            print(f"(now using {brain.model})\n")
            continue
        mode = "auto"
        if user.startswith("/research "):
            mode, user = "research", user.split(maxsplit=1)[1]
        print("\nAI: ", end="", flush=True)
        answer = ""
        for ev in brain.ask(history, user, mode):
            if ev["type"] == "token":
                answer += ev["text"]
                print(ev["text"], end="", flush=True)
            elif ev["type"] == "tool":
                print(f"\n  [{ev['name']}: {ev['args']}]", flush=True)
            elif ev["type"] == "error":
                print(f"\n(error: {ev['text']})", end="")
        history += [{"role": "user", "content": user}, {"role": "assistant", "content": answer}]
        print("\n")


if __name__ == "__main__":
    main()
