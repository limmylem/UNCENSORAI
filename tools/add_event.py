"""Add an event to the Mac's Calendar app (handled in brain.py so the chat shows a card)."""

TOOL = {
    "type": "function",
    "function": {
        "name": "add_event",
        "description": ("Add an event or appointment to the user's Calendar app (it syncs to their iPhone). Work out "
                        "exact dates from today's date."),
        "parameters": {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "start": {"type": "string", "description": "YYYY-MM-DDTHH:MM, or YYYY-MM-DD for an all-day event"},
                "end": {"type": "string", "description": "YYYY-MM-DDTHH:MM. Leave out for one hour (or one day)."},
                "location": {"type": "string"},
                "notes": {"type": "string"},
                "calendar": {"type": "string", "description": "Calendar name, only if the user names one"},
            },
            "required": ["title", "start"],
        },
    },
}


def run(**kw):
    raise RuntimeError("handled by brain.py")
