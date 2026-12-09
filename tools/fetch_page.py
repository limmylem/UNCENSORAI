import requests
from bs4 import BeautifulSoup

TOOL = {
    "type": "function",
    "function": {
        "name": "fetch_page",
        "description": "Download a web page and return its readable text.",
        "parameters": {
            "type": "object",
            "properties": {"url": {"type": "string", "description": "Full URL to read"}},
            "required": ["url"],
        },
    },
}


def run(url):
    r = requests.get(url, timeout=15, headers={"User-Agent": "Mozilla/5.0 (local-ai)"})
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "header", "aside"]):
        tag.decompose()
    text = " ".join(soup.get_text(" ").split())
    return text[:6000]
