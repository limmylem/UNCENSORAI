"""Look through the user's Mail inbox."""
import macapps

TOOL = {
    "type": "function",
    "function": {
        "name": "find_emails",
        "description": ("Find recent emails in the user's Mail app inbox by sender name/address or subject words, e.g. "
                        "to reply to 'Sam's last email' or summarise emails. Returns the newest matches first."),
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "A name, email address or subject word; empty for the latest"},
                           "count": {"type": "integer", "description": "How many (1-10, default 5)"}},
        },
    },
}


def run(query="", count=5):
    return macapps.find_emails(query, count)
