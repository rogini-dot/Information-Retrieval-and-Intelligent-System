"""
Ingests documents into the assistant_kb Chroma collection so the
'docs' / RAG route actually has something to match against.

Put your source files (.txt, .pdf, .docx) into a folder called
"knowledge_base" next to this script, then run:

    python ingest.py

Re-running this script is safe — it wipes and rebuilds the collection
each time, so you can add/remove files and just re-run.
"""

import os
import chromadb
from sentence_transformers import SentenceTransformer

SOURCE_DIR = "knowledge_base"
CHUNK_SIZE = 500       # characters per chunk
CHUNK_OVERLAP = 50     # characters of overlap between chunks

os.makedirs(SOURCE_DIR, exist_ok=True)

model = SentenceTransformer("all-MiniLM-L6-v2")
client = chromadb.PersistentClient(path="chroma_db")

# Wipe and recreate so re-running this script doesn't duplicate chunks
try:
    client.delete_collection("assistant_kb")
except Exception:
    pass
collection = client.create_collection("assistant_kb")


def read_txt(path):
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        return f.read()


def read_pdf(path):
    from pypdf import PdfReader
    reader = PdfReader(path)
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def read_docx(path):
    import docx
    doc = docx.Document(path)
    return "\n".join(p.text for p in doc.paragraphs)


def load_text(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".txt":
        return read_txt(path)
    elif ext == ".pdf":
        return read_pdf(path)
    elif ext == ".docx":
        return read_docx(path)
    else:
        return None


def chunk_text(text, size=CHUNK_SIZE, overlap=CHUNK_OVERLAP):
    chunks = []
    start = 0
    while start < len(text):
        end = start + size
        chunks.append(text[start:end])
        start += size - overlap
    return [c.strip() for c in chunks if c.strip()]


def main():
    files = [f for f in os.listdir(SOURCE_DIR) if not f.startswith(".")]

    if not files:
        print(f"No files found in ./{SOURCE_DIR}/")
        print("Drop in .txt, .pdf, or .docx files and re-run this script.")
        return

    all_chunks = []
    all_ids = []
    all_metadatas = []

    for fname in files:
        path = os.path.join(SOURCE_DIR, fname)
        text = load_text(path)
        if text is None:
            print(f"Skipping unsupported file type: {fname}")
            continue
        if not text.strip():
            print(f"Skipping empty/unreadable file: {fname}")
            continue

        chunks = chunk_text(text)
        for i, chunk in enumerate(chunks):
            all_chunks.append(chunk)
            all_ids.append(f"{fname}_{i}")
            all_metadatas.append({"source": fname})

        print(f"Loaded {fname}: {len(chunks)} chunks")

    if not all_chunks:
        print("No usable content found. Nothing was ingested.")
        return

    print(f"\nEmbedding {len(all_chunks)} chunks...")
    embeddings = model.encode(all_chunks).tolist()

    collection.add(
        ids=all_ids,
        embeddings=embeddings,
        documents=all_chunks,
        metadatas=all_metadatas
    )

    print(f"\nDone. assistant_kb now has {collection.count()} chunks.")


if __name__ == "__main__":
    main()