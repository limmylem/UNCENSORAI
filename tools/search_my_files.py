TOOL = {
    "type": "function",
    "function": {
        "name": "search_my_files",
        "description": ("Search the user's own files on this computer (the folders they added under My files): "
                        "documents, PDFs, notes, spreadsheets. Use it whenever a question might be answered by "
                        "their own files. Returns the most relevant passages with file names and pages."),
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "What to look for, in plain words"}},
            "required": ["query"],
        },
    },
}


def run(query):  # handled by brain.py, which has the model connection
    raise RuntimeError("search_my_files is run by brain.py")
