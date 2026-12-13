import threading
import time
import webview
from app import app

def start_server():
    app.run(host="127.0.0.1", port=5000, debug=False, use_reloader=False, threaded=True)

if __name__ == "__main__":
    server_thread = threading.Thread(target=start_server, daemon=True)
    server_thread.start()
    
    time.sleep(3)  # bumped up from 1.5 to 3 seconds

    webview.create_window(
        "IRIS - AI Assistant",
        "http://127.0.0.1:5000",
        width=1200,
        height=800,
        resizable=True
    )
    webview.start(icon="iris_icon.ico")