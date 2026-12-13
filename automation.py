

"""
Generic 'open an app, paste this content into it, and save' automation.
 
Works for any app already listed in commands.APP_COMMANDS (Notepad,
WordPad, Word, etc.) by:
  1. Launching the app.
  2. Putting the content on the clipboard and pasting it (Ctrl+V) --
     this avoids issues with typing special characters, unicode, or
     long multi-line text one keystroke at a time.
  3. Triggering Save (Ctrl+S). In a brand-new/untitled document this
     opens the app's Save As dialog; in an already-saved file it just
     saves silently.
  4. If a filename was given, typing it into the Save As dialog and
     confirming (including the "replace existing file?" prompt).
 
This simulates real keystrokes and window focus, so it's inherently a bit
timing-sensitive -- if a particular app is slow to open on your machine,
increase its entry in APP_LAUNCH_WAIT below.
 
Requires: pip install pyautogui pyperclip pygetwindow
"""
 
import time
import subprocess
import pyautogui
import pyperclip
import pygetwindow as gw
 
import commands  # reuses the existing APP_COMMANDS name -> exe mapping
 
# Seconds to wait after launching before we start typing. Heavier apps
# (Word, Excel, PowerPoint) need longer than lightweight ones (Notepad).
APP_LAUNCH_WAIT = {
    "notepad": 1.0,
    "wordpad": 1.2,
    "word": 4.0,
    "excel": 4.0,
    "powerpoint": 4.0,
    "paint": 1.5,
}
DEFAULT_LAUNCH_WAIT = 2.0
 
pyautogui.FAILSAFE = True  # moving mouse to a screen corner aborts, as a safety valve
 
 
def _focus_window_for(app_name):
    """Best-effort: find the just-opened app's window by title and focus it."""
    time.sleep(0.5)
    candidates = [w for w in gw.getAllWindows() if w.title and app_name.lower() in w.title.lower()]
    if candidates:
        try:
            candidates[0].activate()
            return True
        except Exception:
            pass
    return False
 
 
def paste_and_save(app_name, content, filename=None):
    """
    Opens app_name (must be a key in commands.APP_COMMANDS), pastes `content`
    into it, and saves. If filename is given, types it into the Save As
    dialog; otherwise accepts whatever the app proposes by default.
 
    Returns (success: bool, message: str).
    """
    app_name = app_name.lower().strip()
    exe = commands.APP_COMMANDS.get(app_name)
    if not exe:
        return False, (
            f"I don't know how to open '{app_name}' yet — add it to "
            f"APP_COMMANDS in commands.py first."
        )
 
    try:
        subprocess.Popen(exe)
    except Exception as e:
        return False, f"Couldn't launch {app_name}: {e}"
 
    time.sleep(APP_LAUNCH_WAIT.get(app_name, DEFAULT_LAUNCH_WAIT))
    _focus_window_for(app_name)
    time.sleep(0.3)
 
    pyperclip.copy(content)
    pyautogui.hotkey("ctrl", "v")
    time.sleep(0.3)
 
    pyautogui.hotkey("ctrl", "s")
    time.sleep(0.8)
 
    if filename:
        pyautogui.typewrite(filename, interval=0.02)
        time.sleep(0.2)
        pyautogui.press("enter")
        time.sleep(0.5)
        # If a file with this name already exists, most apps show an
        # overwrite confirmation with "Yes" as the default button.
        pyautogui.press("enter")
    else:
        time.sleep(0.3)
        pyautogui.press("enter")
 
    return True, (
        f"Pasted the content into {app_name} and saved it"
        + (f" as {filename}." if filename else ".")
    )   
