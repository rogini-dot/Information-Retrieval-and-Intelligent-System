"""
Quick inspector: shows what's actually in your assistant_kb collection
so you can pick a docs test question guaranteed to match.
"""

import chromadb

client = chromadb.PersistentClient(path="chroma_db")
collection = client.get_collection("assistant_kb")

count = collection.count()
print(f"Total chunks in assistant_kb: {count}\n")

if count == 0:
    print("Your knowledge base is EMPTY. That's why every 'docs' test falls through to web search.")
else:
    # Pull a small sample to see what content actually exists
    sample = collection.get(limit=5, include=["documents"])
    print("Sample chunks stored in your KB:\n")
    for i, doc in enumerate(sample["documents"]):
        preview = doc[:200].replace("\n", " ")
        print(f"[{i}] {preview}...\n")