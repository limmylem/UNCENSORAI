import memory

TOOL = {
    "type": "function",
    "function": {
        "name": "remember",
        "description": ("Save a lasting fact about the user (their name, preferences, projects, situation) to "
                        "long-term memory so you know it in future chats. Use it only when the user asks you to "
                        "remember something, or clearly shares a personal detail they'd want remembered."),
        "parameters": {
            "type": "object",
            "properties": {"fact": {"type": "string", "description": "The fact, written about the user, e.g. 'The user's name is Sam'"}},
            "required": ["fact"],
        },
    },
}


def run(fact):
    item = memory.add(fact)
    return "Saved to memory." if item else "Already in memory."
