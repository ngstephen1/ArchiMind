import threading
import time

from . import guest
from .service import initialize, work_once

if __name__ == "__main__":
    initialize()
    if guest.enabled():
        from .guest_worker import run

        threading.Thread(target=run, name="town-guest", daemon=True).start()
    while True:
        if not work_once():
            time.sleep(0.5)
