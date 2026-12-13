"""
Reliable launchers for Windows apps and websites.

Why this exists:
  subprocess.Popen("winword.exe") only works for programs on the PATH
  (notepad.exe, calc.exe, mspaint.exe). Word, Excel, PowerPoint, Chrome,
  Spotify etc. are registered under Windows "App Paths" instead, which
  Popen ignores. os.startfile() goes through the Windows shell, which
  resolves those registrations the same way the Start menu / Win+R does.
"""

import os
import subprocess
import webbrowser


def launch_app(exe):
    """Launch an application by executable name. Returns (ok, error_message)."""
    try:
        os.startfile(exe)
        return True, None
    except OSError:
        pass

    # Fallback: let cmd's `start` resolve it.
    try:
        subprocess.Popen(f'start "" "{exe}"', shell=True)
        return True, None
    except Exception as e:
        return False, str(e)


def open_url(url):
    """Open a URL in the default browser. Returns True if something was launched."""
    try:
        if webbrowser.open(url):
            return True
    except Exception:
        pass

    # webbrowser.open() returns False when it can't find a default browser.
    try:
        os.startfile(url)
        return True
    except Exception:
        return False