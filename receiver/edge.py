"""An X11 InputOnly window claims gestures starting at the panel's top edge."""
import tkinter as tk
from Xlib import X, display
from Xlib.ext import shape


EDGE_HEIGHT = 18


class TopEdge:
    def __init__(self, tk_root, width, height, open_menu, close_menu):
        self.width, self.height = width, height
        self.open_menu, self.close_menu = open_menu, close_menu
        self.conn = display.Display()
        self.root = self.conn.screen().root
        self.window = self.root.create_window(0, 0, width, EDGE_HEIGHT, 0,
            X.CopyFromParent, X.InputOnly, X.CopyFromParent,
            override_redirect=True,
            event_mask=X.ButtonPressMask | X.ButtonReleaseMask | X.Button1MotionMask)
        self.window.set_wm_name("Acer screen edge")
        self.start = None
        self.mode = "edge"
        self.video = None
        self.window.map()
        self.raise_window()
        tk_root.createfilehandler(self.conn.fileno(), tk.READABLE, self.read)

    def raise_window(self):
        self.window.configure(stack_mode=X.Above)
        self.conn.flush()

    def set_mode(self, mode, menu_height=0):
        self.start = None
        self.mode = mode
        self.protect_video()
        if mode == "off":
            self.window.unmap()
        else:
            top = menu_height if mode == "outside" else 0
            height = self.height - menu_height if mode == "outside" else EDGE_HEIGHT
            self.window.configure(x=0, y=top, width=self.width, height=height, stack_mode=X.Above)
            self.window.map()
        self.conn.flush()

    def set_video(self, window_id):
        self.video = self.conn.create_resource_object("window", int(window_id,16)) if window_id else None
        self.protect_video()

    def protect_video(self):
        if self.video:
            # Only change the input shape. The full panel continues to show video.
            area = [(0, EDGE_HEIGHT, self.width, self.height - EDGE_HEIGHT)] if self.mode == "edge" else []
            self.video.shape_rectangles(shape.SO.Set, shape.SK.Input, X.Unsorted, 0, 0, area)
            self.conn.sync()

    def read(self, _fd, _mask):
        while self.conn.pending_events():
            event = self.conn.next_event()
            if event.type == X.ButtonPress and event.detail == 1:
                self.start = event.root_x, event.root_y
            if event.type == X.ButtonRelease and event.detail == 1 and self.start:
                x, y = self.start
                self.start = None
                if self.mode == "outside":
                    self.close_menu()
                elif self.mode == "edge" and event.root_y - y >= 52 and abs(x - event.root_x) < 150:
                    self.open_menu()
