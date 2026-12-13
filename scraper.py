import requests
from bs4 import BeautifulSoup


def scrape_url(url, max_chars=4000):
    """Fetch a specific webpage and extract its text + any tables.
    Returns (data_dict, error_message). data_dict is None if it failed."""
    try:
        headers = {"User-Agent": "Mozilla/5.0 (compatible; KnowledgeAssistantBot/1.0)"}
        resp = requests.get(url, headers=headers, timeout=10)
        resp.raise_for_status()
    except Exception as e:
        return None, f"Could not fetch that page: {e}"

    soup = BeautifulSoup(resp.text, "html.parser")

    for tag in soup(["script", "style", "nav", "footer", "header", "noscript"]):
        tag.decompose()

    text = soup.get_text(separator="\n")
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    cleaned_text = "\n".join(lines)

    tables = []
    for table in soup.find_all("table"):
        rows = []
        for tr in table.find_all("tr"):
            cells = [td.get_text(strip=True) for td in tr.find_all(["td", "th"])]
            if cells:
                rows.append(cells)
        if rows:
            tables.append(rows)

    return {"text": cleaned_text[:max_chars], "tables": tables}, None