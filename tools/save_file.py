import docs

TOOL = {
    "type": "function",
    "function": {
        "name": "save_file",
        "description": ("Save something you've written as a real file for the user, in their Downloads/Local AI folder. "
                        "Use it when they ask for a document, letter, report, CV, spreadsheet, table or file. "
                        "filename decides the type: .docx (Word, from markdown: headings, lists, bold, tables), "
                        ".xlsx (Excel, from a markdown table or CSV), .csv, .md or .txt."),
        "parameters": {
            "type": "object",
            "properties": {
                "filename": {"type": "string", "description": "e.g. 'Cover letter.docx' or 'Budget 2027.xlsx'"},
                "content": {"type": "string", "description": "The full content, in markdown (or CSV for spreadsheets)"},
            },
            "required": ["filename", "content"],
        },
    },
}


def run(filename, content):
    path = docs.save(filename, content)
    return f"Saved as {path.name} in Downloads/Local AI. The user can open it from the chat."
