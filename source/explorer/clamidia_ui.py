"""Controller view of the Terminal Clamidia panel."""

from concurrent.futures import ThreadPoolExecutor
import importlib
import os
from pathlib import Path
import select
import time
from textwrap import wrap

import clamidia_client as vpn

INK = (11, 16, 21)
PANEL = (16, 23, 30)
EDGE = (65, 84, 100)
TEXT = (227, 238, 246)
DIM = (158, 177, 192)
CYAN = (123, 220, 236)
GREEN = (145, 231, 177)
RED = (241, 152, 153)
ROOT = Path(__file__).resolve().parent


class Clamidia:
    def __init__(self, screen):
        self.screen = screen
        self.index = 0
        self.care_plan = False
        self.state = {"label": "Checking status…", "on": False, "detail": ""}
        self.active = None
        self.message = ""
        self.next_poll = 0
        self.worker = ThreadPoolExecutor(max_workers=1)
        self.submit("status")

    def submit(self, operation):
        self.operation = operation
        self.active = self.worker.submit(self.run, operation)

    @staticmethod
    def run(operation):
        if operation == "check":
            return vpn.safe_status(), vpn.diagnose()
        if operation in ("connect", "disconnect"):
            vpn.change(operation == "connect")
            if operation == "connect":
                return vpn.safe_status(), vpn.diagnose()
        return vpn.safe_status(), ""

    def animating(self):
        if self.active:
            return self.active.done()
        if time.monotonic() >= self.next_poll:
            self.submit("status")
        return False

    def close(self):
        self.worker.shutdown(wait=False, cancel_futures=True)

    def handle(self, key):
        if key == "back":
            if not self.care_plan:
                return self.active is not None and self.operation != "status"
            self.care_plan, self.index = False, 2
        elif key in ("up", "down"):
            self.index = (self.index + (1 if key == "down" else -1)) % (2 if self.care_plan else 3)
        elif key == "select":
            if self.care_plan:
                if self.index == 1:
                    self.care_plan, self.index = False, 2
                elif self.active is None:
                    self.submit("status")
            elif self.index == 2:
                self.care_plan, self.index = True, 0
            elif self.active is None:
                self.message = ""
                self.submit("check" if self.index == 1 else "disconnect" if self.state["on"] else "connect")
        return True

    def draw(self):
        if self.active and self.active.done():
            try:
                self.state, message = self.active.result()
                if self.operation != "status":
                    self.message = message
            except vpn.Problem as error:
                self.message = str(error)
            except (OSError, RuntimeError):
                self.message = "The helper or network did not respond."
            self.active = None
            self.next_poll = time.monotonic() + 2

        d = self.screen
        d.box(0, 0, 640, 480, INK)
        d.text("Terminal Clamidia", 28, 28, 26, TEXT)
        d.image(ROOT / "music-mark.png", 581, 27, 27, 27)
        d.rounded(27, 79, 586, 341, 12, EDGE)
        d.rounded(28, 80, 584, 339, 11, PANEL)
        busy = self.active is not None and self.operation != "status"
        d.rounded(49, 111, 9, 9, 4, CYAN if busy else GREEN if self.state["label"] == "Connected" else RED)
        title = {"check": "Checking connection…", "connect": "Starting treatment…",
                 "disconnect": "Stopping treatment…"}
        heading = title[self.operation] if busy else "Care Plan" if self.care_plan else self.state["label"]
        d.text(heading, 68, 102, 20, TEXT, max_width=516)
        detail = ("License saved on this device" if vpn.configured() else "License setup required"
                  ) if self.care_plan else self.state["detail"]
        d.text(detail, 50, 141, 15, DIM, max_width=540)
        d.box(50, 175, 540, 1, EDGE)
        labels = (("Refresh status", "Back") if self.care_plan else
                  ("Stop Treatment" if self.state["on"] else "Start Treatment", "Check for Symptoms", "Care Plan"))
        for index, label in enumerate(labels):
            y = 192 + index * 44
            if index == self.index:
                d.draw_line(50, y + 7, 56, y + 12, CYAN)
                d.draw_line(50, y + 17, 56, y + 12, CYAN)
            d.text(label, 74, y, 19, CYAN if index == self.index else TEXT)
        for index, line in enumerate(wrap(self.message, 62)[:2]):
            d.text(line, 50, 340 + index * 23, 15, DIM, max_width=535)
        d.text("Up / Down Navigate     A Select     B Back", 28, 448, 15, DIM)


def run_handheld(controller):
    """Use the same framebuffer and controller path as Quick Controls."""
    import display as gfx
    from lockscreen import frame_transport

    panel = importlib.import_module("game-panel")
    screen = gfx.Display(offscreen=True)
    fb = None
    app = None
    try:
        if controller.fd is None:
            raise OSError("No handheld controller was detected")
        fb, _, _, paint = frame_transport(screen, panel)
        app = Clamidia(screen)
        dirty = True
        while not Path("/run/muos/safe_quit").exists() and os.getppid() != 1:
            if dirty or app.animating():
                app.draw()
                paint()
                dirty = False
            if not select.select([controller.fd], [], [], .1)[0]:
                continue
            data = os.read(controller.fd, controller.event.size * 32)
            if not data:
                break
            for _, _, kind, code, value in controller.event.iter_unpack(data):
                if kind == 3 and code in panel.HAT and value:
                    key = panel.HAT[code][value > 0]
                elif kind == 1 and value == 1:
                    key = panel.BUTTONS.get(code)
                else:
                    continue
                if key:
                    if not app.handle(key):
                        return
                    dirty = True
    finally:
        if app is not None:
            app.close()
        if controller.fd is not None:
            os.close(controller.fd)
        if fb is not None:
            os.close(fb)
        screen.close()
