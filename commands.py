import os
import re
import subprocess
import webbrowser
from urllib.parse import quote_plus

# Map spoken app names to the Windows executable/command.
# Add more entries here anytime you want IRIS to open something new.
APP_COMMANDS = {
    "notepad": "notepad.exe",
    "calculator": "calc.exe",
    "calc": "calc.exe",
    "paint": "mspaint.exe",
    "file explorer": "explorer.exe",
    "explorer": "explorer.exe",
    "task manager": "taskmgr.exe",
    "control panel": "control.exe",
    "cmd": "cmd.exe",
    "command prompt": "cmd.exe",
    "chrome": "chrome.exe",
    "google chrome": "chrome.exe",
    "edge": "msedge.exe",
    "word": "winword.exe",
    "excel": "excel.exe",
    "powerpoint": "powerpnt.exe",
    "spotify": "spotify.exe",
}

# Map spoken site names to URLs, for "open youtube" etc.
WEBSITE_COMMANDS = {
    "youtube": "https://youtube.com",
    "google": "https://google.com",
    "gmail": "https://mail.google.com",
    "github": "https://github.com",
    "facebook": "https://facebook.com",
    "instagram": "https://instagram.com",
    "twitter": "https://twitter.com",
    "x": "https://x.com",
    "linkedin": "https://linkedin.com",
    "whatsapp": "https://web.whatsapp.com",
    "reddit": "https://reddit.com",
    "netflix": "https://netflix.com",
    "amazon": "https://amazon.com",
    "flipkart": "https://flipkart.com",
    "wikipedia": "https://wikipedia.org",
    "chatgpt": "https://chat.openai.com",
    "claude": "https://claude.ai",
    "outlook": "https://outlook.com",
    "maps": "https://maps.google.com",
    "google maps": "https://maps.google.com",
    "drive": "https://drive.google.com",
    "google drive": "https://drive.google.com",
    "docs": "https://docs.google.com",
    "google docs": "https://docs.google.com",
    "sheets": "https://sheets.google.com",
    "google sheets": "https://sheets.google.com",
    "translate": "https://translate.google.com",
    "google translate": "https://translate.google.com",
    "stackoverflow": "https://stackoverflow.com",
    "stack overflow": "https://stackoverflow.com",
    "quora": "https://quora.com",
    "pinterest": "https://pinterest.com",
    "discord": "https://discord.com",
    "telegram": "https://web.telegram.org",
    "spotify web": "https://open.spotify.com",
    "prime video": "https://primevideo.com",
    "hotstar": "https://hotstar.com",
    "leetcode": "https://leetcode.com",
    "geeksforgeeks": "https://geeksforgeeks.org",
    "w3schools": "https://w3schools.com",
    "canva": "https://canva.com",
    "notion": "https://notion.so",
    "figma": "https://figma.com",
}

# Simple greetings/pleasantries. Keys MUST be lowercase, because the input
# is lowercased before lookup (the old "Stop" key could never match).
CASUAL_REPLIES = {
    "hi": "Hi! I am IRIS. How can I help you?",
    "hii": "Hii! How can I help you?",
    "hello": "Hello! What can I do for you?",
    "hey": "Hey! What do you need?",
    "what is your name": "I am IRIS, your assistant. How can I help you?",
    "stop": "Okay, thank you.",
    "thank you": "You're welcome!",
    "thanks": "You're welcome!",
    "thank you so much": "You're very welcome!",
    "bye": "Goodbye! Talk to you soon.",
    "goodbye": "Goodbye! Have a great day.",
    "how are you": "I'm doing well, thanks for asking! How can I help you today?",
    "good morning": "Good morning! What can I help you with?",
    "good night": "Good night! Let me know if you need anything else.",
}

# Voice input often arrives as "Hey IRIS, can you please open Google?"
# These strip the filler so the command itself is what gets matched.
_FILLER_PREFIX = re.compile(
    r"^(?:(?:hey|hi|ok|okay)[,\s]+)?(?:iris[,\s]+)?"
    r"(?:(?:can|could|would|will)\s+you\s+)?(?:please\s+)?"
)
_FILLER_SUFFIX = re.compile(r"[,\s]+please$")


def normalize(text):
    t = text.lower().strip(" \t\n.,!?;:")
    t = _FILLER_PREFIX.sub("", t)
    t = _FILLER_SUFFIX.sub("", t)
    return t.strip(" .,!?;:")


def clean_target(target):
    target = re.sub(r"^(?:the|my|up)\s+", "", target)
    target = re.sub(r"\s+(?:app|application|website|site)$", "", target)
    return target.strip()


def check_casual_reply(text):
    """Checks for simple greetings/pleasantries. Returns a reply string, or None."""
    key = text.lower().strip(" \t\n.,!?;:")
    return CASUAL_REPLIES.get(key)


def launch_app(command):
    """Start a desktop app. os.startfile goes through the Windows shell, so it
    finds Word/Excel/Chrome/etc. even when they aren't on PATH (Popen can't)."""
    if hasattr(os, "startfile"):  # Windows
        os.startfile(command)
    else:
        subprocess.Popen([command])

def open_site(name, url):
    try:
        if hasattr(os, "startfile"):      # Windows: use the system default handler
            os.startfile(url)
            return f"Opening {name}."
        if webbrowser.open(url):          # fallback for other systems
            return f"Opening {name}."
        return f"I couldn't launch a browser for {name}."
    except Exception as e:
        return f"I couldn't open {name}. Error: {e}"


def try_execute_command(text):
    """
    Returns (handled: bool, response: str or None).
    If handled is False, the caller should fall through to the RAG/LLM pipeline.
    """
    t = normalize(text)
    print(f"[commands] heard: {text!r} -> normalized: {t!r}")

    m = re.match(r"^(?:open|launch|start)\s+(.+)$", t)
    if m:
        target = clean_target(m.group(1))

        if target in WEBSITE_COMMANDS:
            return True, open_site(target, WEBSITE_COMMANDS[target])

        if target in APP_COMMANDS:
            try:
                launch_app(APP_COMMANDS[target])
                return True, f"Opening {target}."
            except FileNotFoundError:
                return True, (f"I couldn't find {target} on this computer. "
                              "Is it installed?")
            except Exception as e:
                return True, f"I couldn't open {target}. Error: {e}"

        # A domain the user said directly, e.g. "open reddit.com"
        if "." in target and " " not in target:
            return True, open_site(target, f"https://{target}")

        return True, (f"I don't know how to open '{target}' yet. "
                      "You can add it to APP_COMMANDS or WEBSITE_COMMANDS in commands.py.")

    m = re.match(r"^search\s+(.+)$", t)
    if m:
        rest = re.sub(r"^for\s+", "", m.group(1).strip())

        ym = re.match(r"^(?:on\s+)?youtube\s+(?:for\s+)?(.+)$", rest)
        if ym:
            query = ym.group(1)
            return True, open_site(
                f"YouTube search for {query}",
                f"https://www.youtube.com/results?search_query={quote_plus(query)}")

        gm = re.match(r"^(?:on\s+)?google\s+(?:for\s+)?(.+)$", rest)
        query = gm.group(1) if gm else rest
        return True, open_site(
            f"Google search for {query}",
            f"https://www.google.com/search?q={quote_plus(query)}")

    return False, None


def handle_command(question):
    """
    Called from query.py BEFORE the RAG/LLM pipeline. Returns a response string
    if the input was a command or greeting, otherwise None.
    """
    casual = check_casual_reply(question)
    if casual is not None:
        return casual

    handled, response = try_execute_command(question)
    if handled:
        return response
    return None