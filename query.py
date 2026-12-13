import os
import re
import json
import chromadb
from sentence_transformers import SentenceTransformer
from groq import Groq
from dotenv import load_dotenv
from tavily import TavilyClient

import commands
from scraper import scrape_url
from action_tools import generate_file, execute_code
from vision import analyze_image
from automation import paste_and_save
import sys

def get_base_path():
    if getattr(sys, 'frozen', False):
        return os.path.dirname(sys.executable)
    else:
        return os.path.dirname(os.path.abspath(__file__))

BASE_DIR = get_base_path()

load_dotenv()

model = SentenceTransformer("all-MiniLM-L6-v2")
client = chromadb.PersistentClient(path=os.path.join(BASE_DIR, "chroma_db"))
collection = client.get_collection("assistant_kb")
groq_client = Groq(api_key=os.getenv("GROQ_API_KEY"))
tavily_client = TavilyClient(api_key=os.getenv("TAVILY_API_KEY"))

RELEVANCE_THRESHOLD = 1.1
URL_PATTERN = re.compile(r'https?://[^\s]+')

CODE_KEYWORDS = ["calculate", "run this code", "execute this code", "using code", "write code to", "compute"]
FILE_KEYWORDS = ["make me an excel", "create an excel", "generate an excel", "make a pdf", "create a pdf", "make an excel", "export to excel"]

# Loosened matching: catches "summarize"/"summarise"/"summery"/"summerize" etc.
# by checking for the stem "summ" + a "riz"/"ris"/"mmar" fragment, instead of
# requiring an exact substring match that a single typo breaks.
SUMMARY_STEM_PATTERN = re.compile(r'\bsumm\w*\b', re.IGNORECASE)
SUMMARY_KEYWORDS = ["summarize", "summarise", "summary of", "summerize", "summarize of"]

# Phrases that mean "the document I just gave you" rather than a specific
# named file. If the user says any of these, prefer the active document
# over trying to parse a filename out of the question.
GENERIC_DOC_REFERENCES = [
    "this pdf", "this document", "this doc", "this resume", "this file",
    "the uploaded document", "the uploaded pdf", "the uploaded file",
    "the document", "the pdf", "uploaded document", "uploaded pdf",
]

SECTION_PATTERN = re.compile(r'(?:section|page)\s*(\d+)', re.IGNORECASE)

# --- Conversation memory ---
MAX_HISTORY_TURNS = 6
_conversation_history = []

# --- Active document tracking ---
# Set the moment a file finishes ingesting (call set_active_document() from
# your upload/ingestion handler, right after chunks are written to Chroma).
# This is what lets "summarize this pdf" / "what does it say about X" work
# without the user having to type the exact filename.
_active_document = None


def set_active_document(filename):
    """Call this immediately after a file is successfully chunked and
    stored in assistant_kb, e.g. at the end of your ingestion pipeline:
        set_active_document(os.path.basename(uploaded_path))
    """
    global _active_document
    _active_document = filename
    print(f"[active_document] now set to: {filename}")


def get_active_document():
    return _active_document


def clear_active_document():
    global _active_document
    _active_document = None


# --- Active image tracking ---
# Same pattern as _active_document. Call set_active_image() from your
# image/screenshot upload handler right after the file is saved to disk,
# e.g.:  query.set_active_image(saved_path)
_active_image_path = None

IMAGE_KEYWORDS = [
    "this image", "this screenshot", "this picture", "this photo",
    "the image", "the screenshot", "the picture", "the photo",
    "uploaded image", "uploaded screenshot", "uploaded picture", "uploaded photo",
    "what's in the image", "what is in the image",
    "what's in this image", "what is in this image",
    "describe the image", "describe this image",
    "read the image", "read this image", "read the screenshot", "read this screenshot",
]


def set_active_image(path):
    global _active_image_path
    _active_image_path = path
    print(f"[active_image] now set to: {path}")


def get_active_image():
    return _active_image_path


def clear_active_image():
    global _active_image_path
    _active_image_path = None


def is_image_question(lowered_question):
    return any(kw in lowered_question for kw in IMAGE_KEYWORDS)


# --- Paste-into-app-and-save requests ---
# e.g. "open notepad and copy paste this and save it",
#      "put that summary in word and save it as dhoni.docx"
PASTE_PHRASES = [
    "copy paste", "copy and paste", "paste this", "paste it",
    "type this into", "put this in", "put that in",
]
SAVE_PHRASES = ["save it", "save this", "and save", "save that"]

# Optional: "save it as <filename>" / "save this as <filename>"
SAVE_AS_PATTERN = re.compile(r'save\s+(?:it|this|that)?\s*as\s+([^\s,]+(?:\.\w+)?)', re.IGNORECASE)


def detect_paste_save_request(question):
    """If this looks like 'open <app> and paste/copy this ... and save it',
    return (app_name, filename_or_None). Otherwise return None.

    app_name is matched against commands.APP_COMMANDS keys, so it works for
    any app already registered there (Notepad, WordPad, Word, etc.) without
    needing app-specific code here."""
    lowered = f" {question.lower().strip()} "

    has_paste = any(p in lowered for p in PASTE_PHRASES)
    has_save = any(p in lowered for p in SAVE_PHRASES)
    if not (has_paste and has_save):
        return None

    matched_app = None
    for app_name in commands.APP_COMMANDS.keys():
        if f" {app_name} " in lowered or f" {app_name}." in lowered:
            matched_app = app_name
            break
    if matched_app is None:
        return None

    filename = None
    m = SAVE_AS_PATTERN.search(lowered)
    if m:
        filename = m.group(1)

    return matched_app, filename


def get_last_assistant_reply():
    """Returns the most recent assistant message from conversation history,
    or None if there isn't one yet. Used as the 'this'/'it' content for
    paste-and-save requests referring to something already said."""
    for msg in reversed(_conversation_history):
        if msg["role"] == "assistant":
            return msg["content"]
    return None


def add_to_history(question, answer):
    _conversation_history.append({"role": "user", "content": question})
    _conversation_history.append({"role": "assistant", "content": answer})
    max_entries = MAX_HISTORY_TURNS * 2
    if len(_conversation_history) > max_entries:
        del _conversation_history[: len(_conversation_history) - max_entries]


def clear_history():
    _conversation_history.clear()


def get_history_messages():
    return list(_conversation_history)


def retrieve(question, top_k=3, source_filename=None):
    """Similarity search. If source_filename is given, restrict the search
    to that document's chunks only (via Chroma metadata filter), so an
    unrelated document in the same collection can't drown out the right one."""
    query_embedding = model.encode([question]).tolist()
    query_kwargs = {
        "query_embeddings": query_embedding,
        "n_results": top_k,
        "include": ["documents", "distances"],
    }
    if source_filename:
        query_kwargs["where"] = {"source": source_filename}

    results = collection.query(**query_kwargs)
    documents = results["documents"][0]
    distances = results["distances"][0]
    return documents, distances


def list_kb_sources():
    try:
        all_meta = collection.get(include=["metadatas"])["metadatas"]
        return sorted(set(m["source"] for m in all_meta if "source" in m))
    except Exception:
        return []


def is_generic_doc_reference(lowered_question):
    return any(phrase in lowered_question for phrase in GENERIC_DOC_REFERENCES)


def looks_like_summary_request(lowered_question):
    """Robust check: matches typos like 'summerize' via the stem pattern,
    plus the explicit keyword list for phrases the stem regex won't catch
    (e.g. 'summary of')."""
    if SUMMARY_STEM_PATTERN.search(lowered_question):
        return True
    return any(kw in lowered_question for kw in SUMMARY_KEYWORDS)


def _normalize_for_matching(text):
    """Lowercase and collapse spaces/underscores/hyphens/dots to a single
    separator, so 'MS-Dhoni-Biography.docx.pdf', 'ms dhoni biography',
    and 'ms_dhoni_biography' all compare equal. This absorbs the mangling
    secure_filename() and casual typing both introduce."""
    text = text.lower()
    return re.sub(r'[\s_\-.]+', ' ', text).strip()


def detect_summary_target(question):
    """Resolve which document a summarize-style question refers to.

    Priority order:
      1. An explicit filename mentioned in the question (e.g. "summarize AI.pdf"),
         matched via normalized comparison so spacing/punctuation differences
         from secure_filename() don't cause a silent miss.
      2. A generic reference ("summarize this pdf/document/resume") -> active document.
      3. Exactly one PDF exists in the KB -> that PDF (last resort, unambiguous case only).

    If the question clearly names a document but it doesn't match anything in
    the KB, returns ("__AMBIGUOUS__", None) so the caller can ask the user to
    clarify instead of silently guessing the active document.

    Returns (source_filename, page_number_or_None), or None if this isn't a
    resolvable summary request at all.
    """
    lowered = question.lower()
    if not looks_like_summary_request(lowered):
        return None

    sources = list_kb_sources()
    if not sources:
        return None

    page_match = SECTION_PATTERN.search(lowered)
    page_number = int(page_match.group(1)) if page_match else None

    normalized_question = _normalize_for_matching(question)

    # 1. Explicit filename match — normalized, so "MS Dhoni Biography" matches
    #    "MS-Dhoni-Biography.docx.pdf" even with different separators.
    matches = []
    for src in sources:
        base = _normalize_for_matching(os.path.splitext(src)[0])
        if base and base in normalized_question:
            matches.append(src)

    if len(matches) == 1:
        return matches[0], page_number

    if len(matches) > 1:
        # Question ambiguously matches more than one document's name — don't
        # guess, let the caller ask which one.
        return "__AMBIGUOUS__", page_number

    # 2. Generic reference ("summarize this document") -> active document.
    #    Only used when the question does NOT already look like it's naming
    #    a specific (but unmatched) file — see step 2b below for that case.
    if is_generic_doc_reference(lowered) and _active_document in sources:
        return _active_document, page_number

    # 2b. If there's more than one document in the KB and the question
    # doesn't match any of them by name and isn't a generic "this document"
    # reference either, it's genuinely unclear which file is meant — don't
    # silently default to the active document, since that produces a
    # confidently wrong summary of the wrong file.
    if len(sources) > 1 and not is_generic_doc_reference(lowered):
        return "__AMBIGUOUS__", page_number

    # 2c. Exactly one document total, or a generic-enough request with only
    # one document to fall back to -> use the active document if set, else
    # the only document present.
    if _active_document in sources:
        return _active_document, page_number
    if len(sources) == 1:
        return sources[0], page_number

    # 3. Last resort: exactly one PDF in the whole KB.
    pdf_sources = [s for s in sources if s.lower().endswith(".pdf")]
    if len(pdf_sources) == 1 and any(w in lowered for w in ["pdf", "document", "doc"]):
        return pdf_sources[0], page_number

    return None


def retrieve_by_source(source_filename, page_number=None):
    where = {"source": source_filename}
    if page_number is not None:
        where = {"$and": [{"source": source_filename}, {"page": page_number}]}
    result = collection.get(where=where, include=["documents", "metadatas"])
    return result["documents"], result["metadatas"]


def generate_answer(question, context_chunks):
    context = "\n\n".join(context_chunks)
    system_prompt = f"""You are a helpful assistant. Answer the question using
ONLY the context below. If the answer isn't in the context, say
you don't know instead of guessing. Use the conversation history to
understand follow-up questions and references to earlier topics.

Context:
{context}"""

    messages = [{"role": "system", "content": system_prompt}]
    messages.extend(get_history_messages())
    messages.append({"role": "user", "content": question})

    response = groq_client.chat.completions.create(
        model="openai/gpt-oss-20b",
        messages=messages,
        temperature=0.2
    )
    return response.choices[0].message.content


def web_search(question, max_results=5):
    try:
        results = tavily_client.search(
            query=question,
            max_results=max_results,
            include_answer=False
        )
        return results.get("results", [])
    except Exception as e:
        print(f"Web search failed: {e}")
        return []


def generate_web_answer(question, search_results):
    if not search_results:
        return "I couldn't find anything relevant on the web for that, sorry."

    context_blocks = []
    for r in search_results:
        title = r.get("title", "Untitled")
        content = r.get("content", "")
        context_blocks.append(f"Source: {title}\n{content}")
    context = "\n\n".join(context_blocks)

    system_prompt = f"""You are a helpful assistant with access to live web search results.
Answer the question using the information below. Be concise and clear,
and mention the source name if it's relevant to trust the answer.
Use the conversation history to understand follow-up questions.

Web results:
{context}"""

    messages = [{"role": "system", "content": system_prompt}]
    messages.extend(get_history_messages())
    messages.append({"role": "user", "content": question})

    response = groq_client.chat.completions.create(
        model="openai/gpt-oss-20b",
        messages=messages,
        temperature=0.3
    )
    return response.choices[0].message.content


def generate_scrape_answer(question, scraped):
    text = scraped["text"]
    tables_note = ""
    if scraped["tables"]:
        tables_note = f"\n\n(This page also contains {len(scraped['tables'])} table(s) of structured data.)"

    system_prompt = f"""You are a helpful assistant with access to the live content of a webpage
the user gave you a link to. Answer the question using only the page content below.
Use the conversation history to understand follow-up questions.

Page content:
{text}
{tables_note}"""

    messages = [{"role": "system", "content": system_prompt}]
    messages.extend(get_history_messages())
    messages.append({"role": "user", "content": question})

    response = groq_client.chat.completions.create(
        model="openai/gpt-oss-20b",
        messages=messages,
        temperature=0.2
    )
    return response.choices[0].message.content


def handle_code_execution(question):
    code_prompt = f"""Write ONLY a Python script (no explanation, no markdown fences)
that solves this task and prints the final result:

Task: {question}
"""
    code_response = groq_client.chat.completions.create(
        model="openai/gpt-oss-20b",
        messages=[{"role": "user", "content": code_prompt}],
        temperature=0
    )
    code = code_response.choices[0].message.content.strip()
    code = code.replace("```python", "").replace("```", "").strip()

    result = execute_code(code)
    log = {
        "tool": "execute_code",
        "reason": "Question implied a calculation/code task",
        "code": code,
        "result": result
    }
    if result["success"]:
        return f"Result: {result['stdout'].strip()}", log
    else:
        return f"Code execution failed: {result.get('error') or result.get('stderr')}", log


def handle_file_generation(question):
    file_type = "pdf" if "pdf" in question.lower() else "xlsx"

    data_prompt = f"""Extract structured data from this request as JSON only, no explanation, no markdown fences.
For xlsx: {{"headers": [...], "rows": [[...], ...]}}
For pdf: {{"text_lines": ["...", "..."]}}

Request: {question}
"""
    data_response = groq_client.chat.completions.create(
        model="openai/gpt-oss-20b",
        messages=[{"role": "user", "content": data_prompt}],
        temperature=0
    )
    raw = data_response.choices[0].message.content.strip()
    raw = raw.replace("```json", "").replace("```", "").strip()

    try:
        data = json.loads(raw)
    except Exception:
        data = {}

    result = generate_file(file_type, data)
    log = {
        "tool": "generate_file",
        "reason": "Question asked for a generated file",
        "file_type": file_type,
        "result": result
    }
    if result["success"]:
        return f"File created: {result['filepath']}", log
    else:
        return f"File generation failed: {result['error']}", log


def ask(question):
    """Returns a tuple: (answer_text, source_type, log)
    source_type is one of: 'command', 'scraper', 'action_code', 'action_file', 'docs', 'web'"""

    command_response = commands.handle_command(question)
    if command_response is not None:
        log = {
            "tool": "command",
            "reason": "Question matched a computer-control command pattern",
            "query": question
        }
        add_to_history(question, command_response)
        return command_response, "command", log

    url_match = URL_PATTERN.search(question)
    if url_match:
        url = url_match.group(0).rstrip('.,)')
        scraped, error = scrape_url(url)
        if error:
            log = {"tool": "scraper", "reason": "URL detected but fetch failed", "url": url, "error": error}
            add_to_history(question, error)
            return error, "scraper", log

        answer = generate_scrape_answer(question, scraped)
        log = {
            "tool": "scraper",
            "reason": "URL detected in question, fetched the live page directly",
            "url": url,
            "tables_found": len(scraped["tables"])
        }
        add_to_history(question, answer)
        return answer, "scraper", log

    lowered = question.lower()

    # --- Image / screenshot questions ---
    # Must be checked before the document/web routing below, otherwise a
    # question like "what's in this screenshot" gets embedded as text and
    # sent to the text similarity search or web search, which can never
    # see the image.
    if is_image_question(lowered):
        if _active_image_path is None:
            answer = "I don't have an image to look at yet — please upload one first."
            log = {
                "tool": "vision",
                "reason": "Question referenced an image, but no active image is set (upload handler may not be calling set_active_image)",
            }
            add_to_history(question, answer)
            return answer, "vision", log

        answer, error = analyze_image(question, _active_image_path)
        if error:
            log = {"tool": "vision", "reason": "Vision model call failed", "error": error, "image_path": _active_image_path}
            add_to_history(question, error)
            return error, "vision", log

        log = {
            "tool": "vision",
            "reason": "Question matched an image-reference pattern; sent active image to vision model",
            "image_path": _active_image_path,
        }
        add_to_history(question, answer)
        return answer, "vision", log

    # --- Paste content into an app and save it ---
    paste_save_target = detect_paste_save_request(question)
    if paste_save_target:
        app_name, filename = paste_save_target
        content = get_last_assistant_reply()

        if not content:
            answer = "I don't have anything recent to paste yet — ask me something first, then tell me to paste and save it."
            log = {
                "tool": "automation",
                "reason": f"Detected paste+save request for '{app_name}' but no prior assistant reply exists to paste",
            }
            add_to_history(question, answer)
            return answer, "command", log

        success, msg_text = paste_and_save(app_name, content, filename)
        log = {
            "tool": "automation",
            "reason": f"Detected paste+save request; pasted last reply into {app_name}",
            "app": app_name,
            "filename": filename,
            "success": success,
        }
        add_to_history(question, msg_text)
        return msg_text, "command", log

    if any(kw in lowered for kw in CODE_KEYWORDS):
        answer, log = handle_code_execution(question)
        add_to_history(question, answer)
        return answer, "action_code", log

    if any(kw in lowered for kw in FILE_KEYWORDS):
        answer, log = handle_file_generation(question)
        add_to_history(question, answer)
        return answer, "action_file", log

    # --- Summarize-style requests ---
    summary_target = detect_summary_target(question)
    if summary_target:
        source_filename, page_number = summary_target

        if source_filename == "__AMBIGUOUS__":
            sources = list_kb_sources()
            options = ", ".join(sources)
            answer = (
                "I've got more than one document and I'm not sure which one you mean. "
                f"Could you say the filename? I have: {options}"
            )
            log = {
                "tool": "docs",
                "reason": "Summary request could not be resolved to a single document (ambiguous or no name match) — asked user to clarify instead of guessing",
                "available_sources": sources,
            }
            add_to_history(question, answer)
            return answer, "docs", log

        docs, metas = retrieve_by_source(source_filename, page_number)
        if docs:
            answer = generate_answer(question, docs)
            log = {
                "tool": "docs",
                "reason": (
                    f"Detected summarize-request for '{source_filename}'"
                    + (f", page {page_number}" if page_number else "")
                    + " — retrieved by exact metadata match instead of similarity search"
                ),
                "chunks_used": len(docs)
            }
            add_to_history(question, answer)
            return answer, "docs", log
        else:
            answer = f"I couldn't find that page/section in {source_filename}."
            log = {
                "tool": "docs",
                "reason": (
                    f"Detected summarize-request for '{source_filename}'"
                    + (f" page {page_number}" if page_number else "")
                    + " but no matching chunks exist in assistant_kb"
                ),
                "chunks_used": 0
            }
            add_to_history(question, answer)
            return answer, "docs", log

    # --- Regular content questions about a document ---
    # If there's an active document and the question either explicitly
    # references "this pdf/document" or there's only one document in the
    # KB, restrict similarity search to that document so an unrelated file
    # in the same collection can't hijack the distance threshold.
    sources = list_kb_sources()
    restrict_to = None
    if is_generic_doc_reference(lowered) and _active_document in sources:
        restrict_to = _active_document
    elif _active_document and len(sources) >= 1 and _active_document in sources:
        # Bias toward the most recently uploaded document by default when
        # there's ambiguity, rather than searching the whole collection
        # (which can pull in stale chunks from an earlier, unrelated upload).
        restrict_to = _active_document

    chunks, distances = retrieve(question, source_filename=restrict_to)

    # If restricting to the active document found nothing useful, fall back
    # to an unrestricted search across the whole KB before giving up.
    if restrict_to and (not chunks or (distances and min(distances) > RELEVANCE_THRESHOLD)):
        chunks, distances = retrieve(question)

    best_distance = min(distances) if distances else None

    if chunks and best_distance is not None and best_distance <= RELEVANCE_THRESHOLD:
        log = {
            "tool": "docs",
            "reason": f"Closest document match (distance {best_distance:.3f}) was within threshold ({RELEVANCE_THRESHOLD})",
            "chunks_used": len(chunks),
            "best_distance": round(best_distance, 4),
            "restricted_to": restrict_to,
        }
        answer = generate_answer(question, chunks)
        add_to_history(question, answer)
        return answer, "docs", log

    log = {
        "tool": "web",
        "reason": (
            f"No close document match (best distance {round(best_distance, 4) if best_distance is not None else 'n/a'} "
            f"> threshold {RELEVANCE_THRESHOLD}), falling back to web search"
        ),
    }
    results = web_search(question)
    log["results_found"] = len(results)
    answer = generate_web_answer(question, results)
    add_to_history(question, answer)
    return answer, "web", log


if __name__ == "__main__":
    while True:
        q = input("\nAsk something (or 'quit'): ")
        if q.lower() == "quit":
            break
        answer, source_type, log = ask(q)
        print(f"\n[{source_type}] {answer}")
        print(f"--- why: {log}")