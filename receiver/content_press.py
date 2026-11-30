"""Observe touchscreen contacts on the dedicated X11 seat for targeted scrolling."""
import logging
import threading

from Xlib import display
from Xlib.ext import xinput


def observe_presses(callback):
    def listen():
        try:
            conn = display.Display()
            root = conn.screen().root
            # Debian's python-xlib exposes XISelectEvents, but predates the
            # XI 2.2 touch-event constants. XI_RawTouchBegin is event 22.
            opcode = conn.display.get_extension_major(xinput.extname)
            xinput.XIQueryVersion(display=conn.display, opcode=opcode, major_version=2, minor_version=2)
            raw_touch_begin = 22
            root.xinput_select_events([(xinput.AllMasterDevices, 1 << raw_touch_begin)])
            conn.sync()
            while True:
                event = conn.next_event()
                if getattr(event, "evtype", None) == raw_touch_begin:
                    point = root.query_pointer()
                    callback(point.root_x, point.root_y)
        except Exception:
            logging.exception("X11 touchscreen observer stopped")

    threading.Thread(target=listen, daemon=True).start()
