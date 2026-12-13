"""
Tests the Tavily web search call in isolation, bypassing query.ask()'s
routing entirely. This tells us whether a "no live web data" problem is:
  (a) the Tavily API/key itself failing, or
  (b) something in ask()'s routing never reaching web_search() at all
      (e.g. the RAG similarity threshold accidentally matching first).

Usage:
    python debug_web_search.py "current gold price in india"
"""

import sys
import os
from dotenv import load_dotenv

load_dotenv()

def main():
    if len(sys.argv) < 2:
        print('Usage: python debug_web_search.py "your question here"')
        sys.exit(1)

    question = " ".join(sys.argv[1:])

    api_key = os.getenv("TAVILY_API_KEY")
    print(f"TAVILY_API_KEY present: {bool(api_key)}")
    if api_key:
        print(f"TAVILY_API_KEY starts with: {api_key[:6]}... (length {len(api_key)})")
    print()

    if not api_key:
        print("DIAGNOSIS: No TAVILY_API_KEY found in environment / .env file.")
        print("Every web search call will fail or be rejected by Tavily before")
        print("it even sends the request. Check your .env file is in the same")
        print("folder you're running from, and that load_dotenv() is called")
        print("before the TavilyClient is constructed.")
        return

    from tavily import TavilyClient
    client = TavilyClient(api_key=api_key)

    print(f"Sending query to Tavily: {question!r}\n")
    try:
        results = client.search(query=question, max_results=5, include_answer=False)
        result_list = results.get("results", [])
        print(f"Tavily returned {len(result_list)} result(s).\n")
        for i, r in enumerate(result_list):
            print(f"--- result {i} ---")
            print("title:", r.get("title"))
            print("url:", r.get("url"))
            print("content snippet:", (r.get("content") or "")[:200])
            print()

        if not result_list:
            print("DIAGNOSIS: Tavily call succeeded but returned zero results.")
            print("This could be an overly narrow/unusual query, a Tavily-side")
            print("issue, or an account/plan limitation. Try a simpler query")
            print("like 'weather today' to sanity-check.")
        else:
            print("DIAGNOSIS: Tavily is working and returning real results.")
            print("If your app still isn't giving you live web answers, the")
            print("problem is upstream in query.py's ask() routing -- likely")
            print("the document similarity search is matching first (check")
            print("RELEVANCE_THRESHOLD) and the question never reaches")
            print("web_search() at all.")

    except Exception as e:
        print(f"DIAGNOSIS: Tavily call raised an exception: {e}")
        print("This usually means an invalid/expired API key, no internet")
        print("access from this machine, or a Tavily-side outage/rate limit.")


if __name__ == "__main__":
    main()