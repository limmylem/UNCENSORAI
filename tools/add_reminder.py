"""Add a reminder to the Mac's Reminders app (handled in brain.py so the chat shows a card)."""

TOOL = {
    "type": "function",
    "function": {
        "name": "add_reminder",
        "description": ("Add a reminder to the user's Reminders app (it syncs to their iPhone). Use it when they say "
                        "'remind me to…' or ask for a to-do. Work out the exact date from today's date."),
        "parameters": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "What to do, e.g. 'Call the garage'"},
                "due": {"type": "string", "description": "When, as YYYY-MM-DDTHH:MM (or YYYY-MM-DD for a whole day). Leave out for no date."},
                "notes": {"type": "string"},
                "list": {"type": "string", "description": "Reminders list name, only if the user names one"},
            },
            "required": ["title"],
        },
    },
}


def run(**kw):
    raise RuntimeError("handled by brain.py")
