"""Read what's on the user's Calendar and due in Reminders."""
import macapps

TOOL = {
    "type": "function",
    "function": {
        "name": "my_calendar",
        "description": "See the user's calendar events and due reminders for today and the next few days.",
        "parameters": {
            "type": "object",
            "properties": {"days": {"type": "integer", "description": "How many days from today (1 = today only)"}},
        },
    },
}


def run(days=1):
    return macapps.agenda(days)
