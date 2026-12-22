import sys
import threading
import time
import urllib.request
import webbrowser

import uvicorn


def launch():
    for _ in range(60):
        try:
            with urllib.request.urlopen("http://127.0.0.1:8765/", timeout=1):
                webbrowser.open("http://127.0.0.1:8765/")
                return
        except OSError:
            time.sleep(0.25)


if __name__ == "__main__":
    if "--open" in sys.argv:
        threading.Thread(target=launch, daemon=True).start()
    uvicorn.run("tradelens.api:app", host="127.0.0.1", port=8765)
