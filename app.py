import os
import json
from flask import Flask, request, jsonify, render_template_string
from werkzeug.utils import secure_filename
from query import ask, model, collection
from kb_utils import read_pdf, chunk_text
from vision import analyze_image
import sys

def get_base_path():
    if getattr(sys, 'frozen', False):
        # Running as a packaged .exe — use the folder the .exe sits in
        return os.path.dirname(sys.executable)
    else:
        # Running normally with python app.py
        return os.path.dirname(os.path.abspath(__file__))

BASE_DIR = get_base_path()

KB_DIR = os.path.join(BASE_DIR, "knowledge_base")
ALLOWED_EXTENSIONS = {".txt", ".pdf"}

IMAGE_DIR = os.path.join(BASE_DIR, "uploaded_images")
ALLOWED_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
IMAGE_KEYWORDS = ["screenshot", "image", "picture", "photo", "diagram", "this pic"]

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 20 * 1024 * 1024  # 20 MB upload limit

os.makedirs(KB_DIR, exist_ok=True)
os.makedirs(IMAGE_DIR, exist_ok=True)

# Start fresh every time the server launches: clear out anything left
# in the knowledge base from a previous run, so the sidebar is empty
# until you upload documents again in this session.
_existing = collection.get()
if _existing["ids"]:
    collection.delete(ids=_existing["ids"])

# Tracks the most recently uploaded image for this session, so
# "what does this screenshot show?" knows which image to look at.
_last_image_path = {"path": None}


def get_document_list():
    data = collection.get()
    sources = set()
    for meta in data["metadatas"]:
        raw_source = meta["source"]
        normalized = os.path.basename(raw_source)
        sources.add(normalized)
    return sorted(sources)


@app.route("/documents")
def documents():
    return jsonify({"documents": get_document_list()})


@app.route("/upload", methods=["POST"])
def upload():
    file = request.files.get("file")
    if not file or file.filename == "":
        return jsonify({"error": "No file provided"}), 400

    filename = secure_filename(file.filename)
    ext = os.path.splitext(filename)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        return jsonify({"error": "Only .txt and .pdf files are supported"}), 400

    path = os.path.join(KB_DIR, filename)
    file.save(path)

    if ext == ".txt":
        with open(path, "r", encoding="utf-8") as f:
            text = f.read()
    else:
        text = read_pdf(path)

    if not text.strip():
        return jsonify({"error": "Could not extract any text from this file"}), 400

    existing = collection.get(where={"source": filename})
    if existing["ids"]:
        collection.delete(ids=existing["ids"])

    chunks = chunk_text(text)
    ids = [f"{filename}_{i}" for i in range(len(chunks))]
    metadatas = [{"source": filename} for _ in chunks]
    embeddings = model.encode(chunks).tolist()

    collection.add(ids=ids, embeddings=embeddings, documents=chunks, metadatas=metadatas)

    return jsonify({
        "message": f"Added {filename} ({len(chunks)} chunks)",
        "documents": get_document_list()
    })


@app.route("/upload-image", methods=["POST"])
def upload_image():
    file = request.files.get("file")
    if not file or file.filename == "":
        return jsonify({"error": "No image provided"}), 400

    filename = secure_filename(file.filename)
    ext = os.path.splitext(filename)[1].lower()
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        return jsonify({"error": "Only .png, .jpg, .jpeg, .webp images are supported"}), 400

    path = os.path.join(IMAGE_DIR, filename)
    file.save(path)
    _last_image_path["path"] = path

    return jsonify({"message": f"Image {filename} ready — ask me what it shows!"})


PAGE = """
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>Knowledge Assistant</title>
<style>
  * { box-sizing: border-box; }
  body {
    margin: 0;
    font-family: 'Segoe UI', system-ui, sans-serif;
    background: #0a0a12;
    color: #eaeaea;
    height: 100vh;
    display: flex;
    justify-content: center;
    align-items: center;
    overflow: hidden;
    position: relative;
  }
  .bg-glow {
    position: fixed;
    width: 600px; height: 600px;
    border-radius: 50%;
    filter: blur(120px);
    opacity: 0.25;
    z-index: 0;
    animation: drift 12s ease-in-out infinite alternate;
  }
  .bg-glow.one { background: #7b2ff7; top: -200px; left: -150px; }
  .bg-glow.two { background: #00d4ff; bottom: -200px; right: -150px; animation-delay: 3s; }
  @keyframes drift {
    from { transform: translate(0,0) scale(1); }
    to { transform: translate(40px,-30px) scale(1.15); }
  }

  .app {
    position: relative;
    z-index: 1;
    width: 100%;
    max-width: 960px;
    height: 88vh;
    display: flex;
    background: rgba(20,20,32,0.65);
    border: 1px solid rgba(255,255,255,0.08);
    border-radius: 22px;
    overflow: hidden;
    box-shadow: 0 25px 70px rgba(0,0,0,0.6);
    backdrop-filter: blur(20px);
  }

  .sidebar {
    width: 260px;
    flex-shrink: 0;
    border-right: 1px solid rgba(255,255,255,0.08);
    display: flex;
    flex-direction: column;
    background: rgba(255,255,255,0.02);
    overflow-y: auto;
  }
  .sidebar-header {
    padding: 22px 20px 14px;
    font-size: 13px;
    font-weight: 600;
    color: #a3a3c2;
    letter-spacing: 0.5px;
    text-transform: uppercase;
  }
  .doc-list {
    padding: 0 14px;
    display: flex;
    flex-direction: column;
    gap: 6px;
  }
  .doc-item {
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 10px 12px;
    border-radius: 10px;
    background: rgba(255,255,255,0.04);
    font-size: 13px;
    color: #d5d5e5;
    word-break: break-all;
    animation: rise 0.25s ease;
  }
  .doc-item .icon { flex-shrink: 0; font-size: 14px; }
  .doc-empty {
    padding: 14px 12px;
    font-size: 12.5px;
    color: #6f6f8a;
    line-height: 1.5;
  }
  .upload-zone {
    margin: 14px;
    padding: 16px;
    border: 1.5px dashed rgba(255,255,255,0.18);
    border-radius: 14px;
    text-align: center;
    cursor: pointer;
    transition: border-color 0.2s, background 0.2s;
  }
  .upload-zone:hover { border-color: #7b2ff7; background: rgba(123,47,247,0.08); }
  .upload-zone.dragover { border-color: #00d4ff; background: rgba(0,212,255,0.1); }
  .upload-zone .icon { font-size: 22px; display: block; margin-bottom: 6px; }
  .upload-zone p { margin: 0; font-size: 12.5px; color: #a3a3c2; }
  .upload-zone span.hint { font-size: 11px; color: #6f6f8a; }
  #fileInput, #imageInput { display: none; }
  .upload-status {
    font-size: 11.5px;
    color: #00d4ff;
    padding: 0 18px 14px;
    min-height: 14px;
  }

  .chat {
    flex: 1;
    display: flex;
    flex-direction: column;
    min-width: 0;
  }
  .header {
    padding: 22px 26px;
    border-bottom: 1px solid rgba(255,255,255,0.08);
    display: flex;
    align-items: center;
    gap: 14px;
  }
  .avatar {
    width: 38px; height: 38px;
    border-radius: 12px;
    background: linear-gradient(135deg, #7b2ff7, #00d4ff);
    display: flex; align-items: center; justify-content: center;
    font-size: 18px;
    box-shadow: 0 0 20px rgba(123,47,247,0.5);
  }
  .header-text h1 { font-size: 16px; font-weight: 600; margin: 0; }
  .header-text p {
    font-size: 12px; color: #8a8aa3; margin: 2px 0 0;
    display: flex; align-items: center; gap: 6px;
  }
  .status-dot {
    width: 7px; height: 7px; border-radius: 50%;
    background: #00e88a; box-shadow: 0 0 8px #00e88a;
    animation: pulse 2s infinite;
  }
  @keyframes pulse { 0%,100% { opacity: 1; } 50% { opacity: 0.4; } }

  .messages {
    flex: 1;
    overflow-y: auto;
    padding: 26px;
    display: flex;
    flex-direction: column;
    gap: 16px;
  }
  .messages::-webkit-scrollbar, .doc-list::-webkit-scrollbar, .sidebar::-webkit-scrollbar { width: 6px; }
  .messages::-webkit-scrollbar-thumb, .doc-list::-webkit-scrollbar-thumb, .sidebar::-webkit-scrollbar-thumb {
    background: rgba(255,255,255,0.15); border-radius: 3px;
  }

  .row { display: flex; gap: 10px; align-items: flex-end; }
  .row.user { flex-direction: row-reverse; }
  .mini-avatar {
    width: 26px; height: 26px; border-radius: 8px; flex-shrink: 0;
    display: flex; align-items: center; justify-content: center; font-size: 13px;
  }
  .mini-avatar.bot { background: linear-gradient(135deg, #7b2ff7, #00d4ff); }
  .mini-avatar.user { background: rgba(255,255,255,0.1); }

  .bubble-wrap { display: flex; flex-direction: column; gap: 4px; max-width: 74%; }
  .row.user .bubble-wrap { align-items: flex-end; }
  .row.bot .bubble-wrap { align-items: flex-start; }

  .bubble {
    padding: 13px 17px;
    border-radius: 16px;
    line-height: 1.55;
    font-size: 14.5px;
    animation: rise 0.28s ease;
  }
  .bubble p { margin: 0 0 8px; white-space: pre-wrap; }
  .bubble p:last-child { margin-bottom: 0; }
  .bubble .bubble-gap { height: 6px; }
  .bubble ul.bubble-list {
    margin: 4px 0 8px;
    padding-left: 20px;
  }
  .bubble ul.bubble-list li {
    margin-bottom: 5px;
    line-height: 1.5;
  }
  .bubble strong { font-weight: 700; color: #fff; }
  .bot .bubble strong { color: #d4c5ff; }
  @keyframes rise {
    from { opacity: 0; transform: translateY(10px) scale(0.98); }
    to { opacity: 1; transform: translateY(0) scale(1); }
  }
  .user .bubble {
    background: linear-gradient(135deg, #7b2ff7, #a855f7);
    color: #fff; font-weight: 500; border-bottom-right-radius: 4px;
    white-space: pre-wrap;
  }
  .bot .bubble {
    background: rgba(255,255,255,0.06);
    border: 1px solid rgba(255,255,255,0.09);
    border-bottom-left-radius: 4px;
  }
  .bot .bubble.system {
    border-color: rgba(0,212,255,0.3);
    color: #b8f0ff;
    font-size: 13px;
    white-space: pre-wrap;
  }

  .source-tag {
    font-size: 10.5px;
    padding: 3px 9px;
    border-radius: 20px;
    letter-spacing: 0.3px;
    font-weight: 600;
    text-transform: uppercase;
  }
  .source-tag.docs { color: #b8a3ff; background: rgba(123,47,247,0.15); }
  .source-tag.web { color: #7fe8ff; background: rgba(0,212,255,0.12); }
  .source-tag.command { color: #9dffb0; background: rgba(0,232,138,0.12); }
  .source-tag.scraper { color: #ffd27f; background: rgba(255,180,50,0.12); }
  .source-tag.vision { color: #ff9fd6; background: rgba(255,47,214,0.12); }

  .typing-row { display: flex; gap: 10px; align-items: flex-end; }
  .typing {
    display: flex; gap: 4px; padding: 14px 17px;
    background: rgba(255,255,255,0.06); border-radius: 16px; border-bottom-left-radius: 4px;
  }
  .typing span {
    width: 6px; height: 6px; background: #a3a3c2; border-radius: 50%;
    animation: bounce 1.2s infinite;
  }
  .typing span:nth-child(2) { animation-delay: 0.2s; }
  .typing span:nth-child(3) { animation-delay: 0.4s; }
  @keyframes bounce {
    0%,60%,100% { transform: translateY(0); opacity: 0.5; }
    30% { transform: translateY(-5px); opacity: 1; }
  }

  .input-bar {
    display: flex; flex-direction: column; align-items: center; gap: 10px;
    padding: 20px 22px 24px;
    border-top: 1px solid rgba(255,255,255,0.08);
    background: rgba(255,255,255,0.02);
  }

  .text-row {
    display: flex; gap: 10px; width: 100%;
  }
  .text-row input[type=text] {
    flex: 1; background: rgba(255,255,255,0.07);
    border: 1px solid rgba(255,255,255,0.1); border-radius: 13px;
    padding: 12px 16px; color: #eaeaea; font-size: 14px; outline: none;
    transition: border 0.2s, background 0.2s;
  }
  .text-row input[type=text]:focus { border-color: #7b2ff7; background: rgba(255,255,255,0.1); }
  .text-row button {
    background: linear-gradient(135deg, #7b2ff7, #00d4ff);
    border: none; border-radius: 13px; padding: 0 22px;
    font-weight: 600; color: #fff; cursor: pointer; font-size: 13.5px;
  }
  .text-row button:hover { opacity: 0.9; }

  .mic-btn {
    background: linear-gradient(135deg, #7b2ff7, #00d4ff);
    border: none;
    border-radius: 50%;
    width: 68px;
    height: 68px;
    cursor: pointer;
    font-size: 26px;
    color: #fff;
    box-shadow: 0 6px 24px rgba(123,47,247,0.45);
    transition: transform 0.15s, box-shadow 0.2s;
    display: flex;
    align-items: center;
    justify-content: center;
  }
  .mic-btn:hover { transform: translateY(-2px) scale(1.03); box-shadow: 0 8px 28px rgba(123,47,247,0.6); }
  .mic-btn.listening {
    animation: mic-pulse 1s infinite;
  }
  @keyframes mic-pulse {
    0% { box-shadow: 0 0 0 0 rgba(0,212,255,0.55); }
    70% { box-shadow: 0 0 0 18px rgba(0,212,255,0); }
    100% { box-shadow: 0 0 0 0 rgba(0,212,255,0); }
  }
  .mic-btn:disabled { opacity: 0.5; cursor: not-allowed; animation: none; }

  .mic-status {
    font-size: 12.5px;
    color: #8a8aa3;
    min-height: 16px;
    text-align: center;
  }

  .empty {
    margin: auto; text-align: center; color: #6f6f8a;
    font-size: 14px; max-width: 260px; line-height: 1.6;
  }
  .empty .big { font-size: 30px; display: block; margin-bottom: 10px; }
</style>
</head>
<body>
  <div class="bg-glow one"></div>
  <div class="bg-glow two"></div>

  <div class="app">
    <div class="sidebar">
      <div class="sidebar-header">Knowledge Base</div>
      <div class="doc-list" id="docList">
        <div class="doc-empty">No documents yet. Upload one below.</div>
      </div>
      <div class="upload-zone" id="uploadZone">
        <span class="icon">⬆</span>
        <p>Click or drop a file</p>
        <span class="hint">.txt or .pdf</span>
      </div>
      <input type="file" id="fileInput" accept=".txt,.pdf">
      <div class="upload-status" id="uploadStatus"></div>

      <div class="upload-zone" id="imageZone">
        <span class="icon">🖼️</span>
        <p>Click or drop an image</p>
        <span class="hint">.png .jpg .webp</span>
      </div>
      <input type="file" id="imageInput" accept=".png,.jpg,.jpeg,.webp">
      <div class="upload-status" id="imageStatus"></div>
    </div>

    <div class="chat">
      <div class="header">
        <div class="avatar">✦</div>
        <div class="header-text">
          <h1>Knowledge Assistant</h1>
          <p><span class="status-dot"></span> Ask, search, or command — all in one place</p>
        </div>
      </div>

      <div class="messages" id="messages">
        <div class="empty" id="empty">
          <span class="big">✦</span>
          One assistant. Every answer — from your files, the web, an image, or your machine.
        </div>
      </div>

      <div class="input-bar">
        <div class="text-row">
          <input type="text" id="q" placeholder="Type a question, or paste a link..." autocomplete="off">
          <button id="sendBtn" onclick="sendTyped()">Ask</button>
        </div>
        <button class="mic-btn" id="micBtn" onclick="toggleListen()">🎤</button>
        <div class="mic-status" id="micStatus">Tap to ask, or type above</div>
      </div>
    </div>
  </div>

<script>
const messagesEl = document.getElementById('messages');
const empty = document.getElementById('empty');
const docList = document.getElementById('docList');
const uploadZone = document.getElementById('uploadZone');
const fileInput = document.getElementById('fileInput');
const uploadStatus = document.getElementById('uploadStatus');
const micBtn = document.getElementById('micBtn');
const micStatus = document.getElementById('micStatus');
const qInput = document.getElementById('q');
const sendBtnEl = document.getElementById('sendBtn');
const imageZone = document.getElementById('imageZone');
const imageInput = document.getElementById('imageInput');
const imageStatus = document.getElementById('imageStatus');

function sendTyped() {
  const question = qInput.value.trim();
  if (!question) return;
  qInput.value = '';
  send(question);
}
qInput.addEventListener('keydown', e => { if (e.key === 'Enter') sendTyped(); });

const SOURCE_LABELS = {
  docs: '📄 From your documents',
  web: '🌐 From the web',
  command: '⚙️ Command executed',
  scraper: '🔗 From that link',
  vision: '🖼️ From the image'
};

function formatAnswer(raw) {
  let text = raw
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;');

  text = text.replace(/\\*\\*(.+?)\\*\\*/g, '<strong>$1</strong>');

  const lines = text.split(/\\n/);
  let html = '';
  let inList = false;

  for (let line of lines) {
    const trimmed = line.trim();
    const isBullet = /^[-*•]\\s+/.test(trimmed);
    const isNumbered = /^\\d+[.)]\\s+/.test(trimmed);

    if (isBullet || isNumbered) {
      if (!inList) { html += '<ul class="bubble-list">'; inList = true; }
      const content = trimmed.replace(/^[-*•]\\s+/, '').replace(/^\\d+[.)]\\s+/, '');
      html += '<li>' + content + '</li>';
    } else {
      if (inList) { html += '</ul>'; inList = false; }
      if (trimmed === '') {
        html += '<div class="bubble-gap"></div>';
      } else {
        html += '<p>' + trimmed + '</p>';
      }
    }
  }
  if (inList) html += '</ul>';

  return html;
}

function addRow(text, who, opts = {}) {
  if (empty) empty.remove();
  const row = document.createElement('div');
  row.className = 'row ' + who;

  const avatar = document.createElement('div');
  avatar.className = 'mini-avatar ' + who;
  avatar.textContent = who === 'user' ? '🙂' : '✦';

  const wrap = document.createElement('div');
  wrap.className = 'bubble-wrap';

  const bubble = document.createElement('div');
  bubble.className = 'bubble' + (opts.system ? ' system' : '');
  if (who === 'bot' && !opts.system) {
    bubble.innerHTML = formatAnswer(text);
  } else {
    bubble.textContent = text;
  }
  wrap.appendChild(bubble);

  if (opts.sourceType && SOURCE_LABELS[opts.sourceType]) {
    const tag = document.createElement('div');
    tag.className = 'source-tag ' + opts.sourceType;
    tag.textContent = SOURCE_LABELS[opts.sourceType];
    wrap.appendChild(tag);
  }

  row.appendChild(avatar);
  row.appendChild(wrap);
  messagesEl.appendChild(row);
  messagesEl.scrollTop = messagesEl.scrollHeight;
}

function addTyping() {
  const row = document.createElement('div');
  row.className = 'typing-row';
  row.id = 'typingIndicator';
  row.innerHTML = '<div class="mini-avatar bot">✦</div><div class="typing"><span></span><span></span><span></span></div>';
  messagesEl.appendChild(row);
  messagesEl.scrollTop = messagesEl.scrollHeight;
}
function removeTyping() {
  const el = document.getElementById('typingIndicator');
  if (el) el.remove();
}

function send(question) {
  if (!question) return;
  addRow(question, 'user');
  micBtn.disabled = true;
  sendBtnEl.disabled = true;
  micStatus.textContent = 'Thinking...';
  addTyping();

  fetch('/ask', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({question: question})
  })
  .then(r => r.json())
  .then(data => {
    removeTyping();
    addRow(data.answer, 'bot', { sourceType: data.type });
    speak(data.answer);
    micBtn.disabled = false;
    sendBtnEl.disabled = false;
    micStatus.textContent = 'Tap to ask, or type above';
  })
  .catch(() => {
    removeTyping();
    addRow('Something went wrong. Please try again.', 'bot');
    micBtn.disabled = false;
    sendBtnEl.disabled = false;
    micStatus.textContent = 'Tap to ask, or type above';
  });
}

function renderDocs(docs) {
  docList.innerHTML = '';
  if (!docs.length) {
    docList.innerHTML = '<div class="doc-empty">No documents yet. Upload one below.</div>';
    return;
  }
  docs.forEach(name => {
    const item = document.createElement('div');
    item.className = 'doc-item';
    const icon = name.toLowerCase().endsWith('.pdf') ? '📕' : '📄';
    item.innerHTML = '<span class="icon">' + icon + '</span><span>' + name + '</span>';
    docList.appendChild(item);
  });
}

function loadDocuments() {
  fetch('/documents').then(r => r.json()).then(data => renderDocs(data.documents));
}

function uploadFile(file) {
  const formData = new FormData();
  formData.append('file', file);
  uploadStatus.textContent = 'Uploading ' + file.name + '...';

  fetch('/upload', { method: 'POST', body: formData })
    .then(r => r.json())
    .then(data => {
      if (data.error) {
        uploadStatus.textContent = data.error;
        return;
      }
      uploadStatus.textContent = '';
      renderDocs(data.documents);
      addRow(data.message, 'bot', { system: true });
    })
    .catch(() => { uploadStatus.textContent = 'Upload failed. Try again.'; });
}

uploadZone.addEventListener('click', () => fileInput.click());
fileInput.addEventListener('change', () => {
  if (fileInput.files.length) uploadFile(fileInput.files[0]);
  fileInput.value = '';
});
uploadZone.addEventListener('dragover', e => { e.preventDefault(); uploadZone.classList.add('dragover'); });
uploadZone.addEventListener('dragleave', () => uploadZone.classList.remove('dragover'));
uploadZone.addEventListener('drop', e => {
  e.preventDefault();
  uploadZone.classList.remove('dragover');
  if (e.dataTransfer.files.length) uploadFile(e.dataTransfer.files[0]);
});

function uploadImage(file) {
  const formData = new FormData();
  formData.append('file', file);
  imageStatus.textContent = 'Uploading ' + file.name + '...';

  fetch('/upload-image', { method: 'POST', body: formData })
    .then(r => r.json())
    .then(data => {
      if (data.error) {
        imageStatus.textContent = data.error;
        return;
      }
      imageStatus.textContent = '';
      addRow(data.message, 'bot', { system: true });
    })
    .catch(() => { imageStatus.textContent = 'Upload failed. Try again.'; });
}

imageZone.addEventListener('click', () => imageInput.click());
imageInput.addEventListener('change', () => {
  if (imageInput.files.length) uploadImage(imageInput.files[0]);
  imageInput.value = '';
});
imageZone.addEventListener('dragover', e => { e.preventDefault(); imageZone.classList.add('dragover'); });
imageZone.addEventListener('dragleave', () => imageZone.classList.remove('dragover'));
imageZone.addEventListener('drop', e => {
  e.preventDefault();
  imageZone.classList.remove('dragover');
  if (e.dataTransfer.files.length) uploadImage(e.dataTransfer.files[0]);
});

// ---- Voice input (speech-to-text) ----
let recognition = null;
let listening = false;
const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;

if (SpeechRecognition) {
  recognition = new SpeechRecognition();
  recognition.continuous = false;
  recognition.interimResults = false;
  recognition.lang = 'en-US';

  recognition.onstart = () => {
    listening = true;
    micBtn.classList.add('listening');
    micStatus.textContent = 'Listening...';
  };

  recognition.onresult = (event) => {
    const transcript = event.results[0][0].transcript;
    send(transcript);
  };

  recognition.onerror = (event) => {
    console.error('Speech recognition error:', event.error);
    if (event.error === 'not-allowed') {
      addRow('Mic access was blocked. Allow microphone permission in your browser and try again.', 'bot', { system: true });
      micStatus.textContent = 'Mic blocked';
    } else if (event.error === 'no-speech') {
      micStatus.textContent = "Didn't catch that — tap to try again";
    } else {
      micStatus.textContent = 'Tap to ask, or type above';
    }
  };

  recognition.onend = () => {
    listening = false;
    micBtn.classList.remove('listening');
    if (micStatus.textContent === 'Listening...') {
      micStatus.textContent = 'Tap to ask, or type above';
    }
  };
} else {
  micBtn.disabled = true;
  micStatus.textContent = 'Voice not supported in this browser — you can still type above';
}

function toggleListen() {
  if (!recognition) return;
  if (listening) {
    recognition.stop();
  } else {
    window.speechSynthesis.cancel();
    recognition.start();
  }
}

function cleanForSpeech(text) {
  return text
    .replace(/```[\\s\\S]*?```/g, '')
    .replace(/[*_~`#]/g, '')
    .replace(/["\\u201C\\u201D'\\u2018\\u2019]/g, '')
    .replace(/[<>{}\\[\\]]/g, '')
    .replace(/\\s+/g, ' ')
    .trim();
}

function speak(text) {
  if (!window.speechSynthesis) return;
  window.speechSynthesis.cancel();
  const cleanText = cleanForSpeech(text);
  const utter = new SpeechSynthesisUtterance(cleanText);
  utter.rate = 1;
  utter.pitch = 1;
  window.speechSynthesis.speak(utter);
}

loadDocuments();
</script>
</body>
</html>
"""


@app.route("/")
def home():
    return render_template_string(PAGE)


@app.route("/ask", methods=["POST"])
def ask_route():
    question = request.json["question"]

    if _last_image_path["path"] and any(kw in question.lower() for kw in IMAGE_KEYWORDS):
        answer, error = analyze_image(question, _last_image_path["path"])
        log = {
            "tool": "vision",
            "reason": "Question referenced an image and a recent upload exists",
            "image": _last_image_path["path"]
        }
        print("Explainability log:", log)
        if error:
            return jsonify({"answer": error, "type": "vision"})
        return jsonify({"answer": answer, "type": "vision"})

    answer, source_type, log = ask(question)
    print("Explainability log:", log)
    return jsonify({"answer": answer, "type": source_type})

FACE_DATA_FILE = os.path.join(BASE_DIR, "face_descriptor.json")


@app.route("/api/face-descriptor", methods=["GET"])
def get_face_descriptor():
    """Returns the previously enrolled face descriptor, or 404 if none exists yet."""
    if not os.path.exists(FACE_DATA_FILE):
        return jsonify({"error": "not enrolled"}), 404

    with open(FACE_DATA_FILE, "r") as f:
        data = json.load(f)
    return jsonify(data), 200


@app.route("/api/face-descriptor", methods=["POST"])
def save_face_descriptor():
    """Saves a new face descriptor (enrollment). Overwrites any previous one."""
    body = request.get_json()
    descriptor = body.get("descriptor")

    if not descriptor or not isinstance(descriptor, list):
        return jsonify({"error": "invalid descriptor"}), 400

    with open(FACE_DATA_FILE, "w") as f:
        json.dump({"descriptor": descriptor}, f)

    return jsonify({"success": True}), 200


if __name__ == "__main__":
    app.run(debug=True)