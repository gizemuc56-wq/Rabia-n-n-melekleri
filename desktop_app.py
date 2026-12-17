import socket
import threading
import time
import webview
from app import app

PORT = 5055


def sunucuyu_baslat():
    app.run(host="127.0.0.1", port=PORT, debug=False, use_reloader=False)


def port_hazir_mi():
    for _ in range(50):
        try:
            with socket.create_connection(("127.0.0.1", PORT), timeout=0.2):
                return True
        except OSError:
            time.sleep(0.1)
    return False


if __name__ == "__main__":
    threading.Thread(target=sunucuyu_baslat, daemon=True).start()
    port_hazir_mi()

    webview.create_window(
        title="Kış Rotası — Acil Müdahale Paneli",
        url=f"http://127.0.0.1:{PORT}",
        width=1240,
        height=840,
        resizable=True,
    )
    webview.start()