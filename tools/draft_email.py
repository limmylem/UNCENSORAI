"""Open an email draft in Mail (handled in brain.py so the chat shows a card). Never sends."""

TOOL = {
    "type": "function",
    "function": {
        "name": "draft_email",
        "description": ("Write an email for the user and open it as a draft in their Mail app, ready for them to check "
                        "and send (it is never sent automatically). To reply to an email, first use find_emails and "
                        "pass its id as reply_to."),
        "parameters": {
            "type": "object",
            "properties": {
                "to": {"type": "string", "description": "Recipient email address (not needed for replies)"},
                "subject": {"type": "string"},
                "body": {"type": "string", "description": "The full email text, signed off naturally"},
                "reply_to": {"type": "string", "description": "The id of the email being replied to, from find_emails"},
            },
            "required": ["body"],
        },
    },
}


def run(**kw):
    raise RuntimeError("handled by brain.py")
