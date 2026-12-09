from ddgs import DDGS

TOOL = {
    "type": "function",
    "function": {
        "name": "web_search",
        "description": "Search the internet. Returns titles, URLs and snippets.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "What to search for"},
                "max_results": {"type": "integer", "description": "How many results (default 5)"},
            },
            "required": ["query"],
        },
    },
}


def run(query, max_results=5):
    results = DDGS().text(query, max_results=int(max_results))
    if not results:
        return "No results."
    return "\n\n".join(f"{r['title']}\n{r['href']}\n{r['body']}" for r in results)
