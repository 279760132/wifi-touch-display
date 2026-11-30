#!/usr/bin/env python3
"""Touch-operated Moonlight receiver for a dedicated X11 seat."""
import ipaddress
import json
import logging
import os
from pathlib import Path
import queue
import re
import secrets
import signal
import socket
import subprocess
import tempfile
import threading
import time
import tkinter as tk

from edge import EDGE_HEIGHT, TopEdge
from content_press import observe_presses
from control import ControlSocket

HERE = Path(__file__).resolve().parent
SETTINGS = Path.home() / ".config/acer-screen/settings.json"
LOG = Path.home() / ".local/state/acer-screen"
LOG.mkdir(mode=0o700, parents=True, exist_ok=True)
logging.basicConfig(filename=str(LOG / "panel.log"), level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(message)s")
NAMES = {"win": "Windows", "mac": "Mac"}
BG = "#161b23"
ACTIVE = "#21566b"
BACKLIGHT = Path("/sys/class/backlight/intel_backlight")
RATES = (30, 60)


def preferred_rate(options):
    return 60 if options.get("fps") == 60 else 30


def cli(host, application, codec, fps):
    return [str(HERE / "moonlight"), "stream", host, application, "--resolution", "1920x1200",
            "--fps", str(fps), "--bitrate", "10000", "--video-codec", codec, "--no-hdr", "--no-yuv444",
            "--display-mode", "windowed", "--absolute-mouse",
            "--no-touchscreen-trackpad", "--no-quit-after", "--no-keep-awake"]


def run(*args):
    try:
        result = subprocess.run(args, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                timeout=3, check=False)
        if result.returncode:
            logging.warning("Local UI command %s failed (%s): %s", args[0], result.returncode,
                            result.stderr.strip()[:250])
        return result.stdout.strip()
    except (OSError, subprocess.TimeoutExpired) as error:
        logging.warning("Local UI command %s failed: %s", args[0], error)
        return ""


class Receiver:
    def __init__(self, root):
        self.r = root
        self.r.title("Acer 副屏")
        self.r.configure(bg=BG)
        self.width = root.winfo_screenwidth()
        self.height = root.winfo_screenheight()
        self.bar = 96
        self.r.geometry(f"{self.width}x{self.bar}+0+0")
        # The menu must stack above a screen-sized SDL window even when it has focus.
        self.r.overrideredirect(True)
        self.r.withdraw()
        self.buttons = {}
        self.status = tk.StringVar(value="选择一台主机")
        self.child = self.window = self.active = None
        self.pending = self.last_error = None
        self.fps = 30
        self.negotiated_fps = None
        self.dialog = self.pair_child = self.cover = None
        self.probe = 0
        self.responses = queue.SimpleQueue()
        self.last_touch = time.monotonic()
        self.point = None
        self.idle = 300
        self.launch_time = 0.0
        self.window_check = 0.0
        self.menu_open = False
        self.menu_timer = None
        self.r.bind_all("<ButtonPress>", self.touch, add="+")
        self.row = tk.Frame(root, bg=BG)
        self.row.pack(side="top", fill="x")
        self.add("win", "Windows", lambda: self.choose("win"))
        self.add("mac", "Mac", lambda: self.choose("mac"))
        self.add("up", "上滚", lambda: self.scroll(4))
        self.add("down", "下滚", lambda: self.scroll(5))
        self.add("off", "熄屏", self.blank)
        self.add("settings", "配对", self.configure)
        self.add("close", "收起", self.hide_menu)
        self.add("dimmer", "亮度 −", lambda: self.adjust_brightness(-1))
        self.brightness = tk.StringVar(value="—")
        tk.Label(self.row, textvariable=self.brightness, width=5, bg=BG, fg="white",
                 font=("sans-serif", 19)).pack(side="left")
        self.add("brighter", "亮度 ＋", lambda: self.adjust_brightness(1))
        self.rate_buttons = self.rate_choices(self.row, lambda fps: self.set_rate(self.active, fps))
        tk.Label(self.row, textvariable=self.status, bg=BG, fg="#d7e3e8", font=("sans-serif", 16),
                 wraplength=340, justify="left").pack(side="left", padx=12)
        self.standby = tk.Toplevel(root, bg=BG)
        self.standby.attributes("-type", "desktop")
        self.standby.geometry(f"{self.width}x{self.height}+0+0")
        self.standby.title("Acer 副屏待机")
        tk.Label(self.standby, text="从屏幕顶边向下滑动，选择 Windows 或 Mac", bg=BG,
                 fg="#c6d8de", font=("sans-serif", 24)).place(relx=.5,rely=.5,anchor="center")
        self.standby.lower()
        self.read_settings()
        self.edge = TopEdge(root, self.width, self.height, self.show_menu, self.hide_menu)
        observe_presses(self.content_press)
        self.commands = ControlSocket(root, self.control)
        self.tick()

    def add(self, key, label, action):
        button = tk.Button(self.row, text=label, command=action, font=("sans-serif", 19),
                           bg="#293642", activebackground=ACTIVE, activeforeground="white",
                           fg="white", relief="flat", padx=22, pady=10, borderwidth=0, takefocus=False)
        button.pack(side="left", fill="y", padx=(6, 0), pady=9)
        self.buttons[key] = button

    def rate_choices(self, parent, change):
        tk.Label(parent, text="帧率", bg=BG, fg="white", font=("sans-serif", 17)).pack(side="left", padx=(14, 3))
        buttons = {}
        for rate in RATES:
            button = tk.Button(parent, text=f"{rate} 帧", width=7, pady=9, relief="flat",
                               fg="white", bg="#293642", activebackground=ACTIVE, activeforeground="white",
                               disabledforeground="#b4c7cf", font=("sans-serif", 17), takefocus=False,
                               command=lambda rate=rate: change(rate))
            button.pack(side="left", padx=3, pady=8)
            buttons[rate] = button
        return buttons

    @staticmethod
    def mark_rate(buttons, current, enabled=True):
        for rate, button in buttons.items():
            selected = rate == current
            button.configure(text=("✓ " if selected else "") + f"{rate} 帧",
                             bg=ACTIVE if selected else "#293642", state="normal" if enabled else "disabled")

    def stream_rate(self):
        if self.negotiated_fps is None and self.active and self.window:
            try:
                with (LOG / f"{self.active}.log").open("rb") as log:
                    match = re.search(rb"Video stream is \d+x\d+x(\d+)", log.read(1 << 17))
                if match:
                    self.negotiated_fps = int(match.group(1))
            except OSError:
                pass
        return self.negotiated_fps

    def refresh_rates(self):
        actual = self.stream_rate()
        self.mark_rate(self.rate_buttons, actual, enabled=actual is not None and self.pending is None)

    def set_rate(self, key, rate, notice=None):
        if key not in NAMES or rate not in RATES:
            return
        self.touch()
        feedback = notice or self.status
        if self.active == key and (self.pending or not self.stream_rate()):
            feedback.set(f"{NAMES[key]} 正在连接，请稍后再切换")
            return
        try:
            try:
                data = json.loads(SETTINGS.read_text())
            except FileNotFoundError:
                data = {}
            options = data.setdefault(key, {})
            if preferred_rate(options) != rate:
                options["fps"] = rate
                self.write_settings(data)
        except (OSError, ValueError, AttributeError, TypeError) as error:
            logging.warning("Could not save stream preference: %s", error)
            feedback.set("保存帧率失败，请重试")
            return
        if self.active == key and self.child and self.stream_rate() != rate:
            if self.dialog:
                self.close_dialog()
            self.choose(key, reconnect=True)
            self.refresh_rates()
            return
        feedback.set(f"{NAMES[key]} 已设为 {rate} 帧")

    def touch(self, _event=None):
        self.last_touch = time.monotonic()
        if getattr(self, "menu_open", False):
            self.set_timer()

    def show_menu(self):
        if self.cover or self.dialog:
            return
        self.touch()
        self.refresh_brightness()
        self.refresh_rates()
        self.menu_open = True
        self.edge.set_mode("outside", self.bar)
        self.r.deiconify()
        self.r.geometry(f"{self.width}x{self.bar}+0+0")
        self.r.update_idletasks()
        self.r.lift()
        self.set_timer()

    def refresh_brightness(self):
        try:
            level = int((BACKLIGHT / "actual_brightness").read_text())
            maximum = int((BACKLIGHT / "max_brightness").read_text())
            self.brightness.set(f"{round(100 * level / maximum)}%")
            self.buttons["dimmer"].configure(state="normal" if level > max(1, round(maximum / 10)) else "disabled")
            self.buttons["brighter"].configure(state="normal" if level < maximum else "disabled")
        except (OSError, ValueError, ZeroDivisionError):
            self.brightness.set("不可用")
            for key in ("dimmer", "brighter"):
                self.buttons[key].configure(state="disabled")

    def adjust_brightness(self, direction):
        self.touch()
        try:
            maximum = int((BACKLIGHT / "max_brightness").read_text())
            requested = int((BACKLIGHT / "brightness").read_text())
            step = max(1, round(maximum / 10))
            level = min(maximum, max(step, requested + direction * step))
            subprocess.run(["busctl", "--system", "call", "org.freedesktop.login1",
                            "/org/freedesktop/login1/session/self", "org.freedesktop.login1.Session",
                            "SetBrightness", "ssu", "backlight", BACKLIGHT.name, str(level)],
                           check=True, timeout=2, capture_output=True)
            self.refresh_brightness()
            self.r.after(120, self.refresh_brightness)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            logging.warning("Backlight update failed: %s", error)
            self.refresh_brightness()
            self.status.set("亮度调节失败，请稍后重试")

    def set_timer(self):
        if self.menu_timer:
            self.r.after_cancel(self.menu_timer)
        self.menu_timer = self.r.after(6500, self.hide_menu)

    def hide_menu(self):
        was_open = self.menu_open
        self.menu_open = False
        if self.menu_timer:
            self.r.after_cancel(self.menu_timer)
            self.menu_timer = None
        if was_open and self.window and not self.cover and not self.dialog:
            # Move the pointer away from OS hot corners while the menu still owns input.
            x, y = self.point or (self.width // 2, self.height // 2)
            run("xdotool", "mousemove", str(x), str(y))
        self.r.withdraw()
        if not self.cover and not self.dialog:
            self.edge.set_mode("edge")

    def write_settings(self, data):
        try:
            mode = SETTINGS.stat().st_mode & 0o777
        except FileNotFoundError:
            mode = 0o600
        with tempfile.NamedTemporaryFile(mode="w", dir=SETTINGS.parent, delete=False) as file:
            temp = Path(file.name)
            try:
                os.fchmod(file.fileno(), mode)
                json.dump(data, file, indent=2)
                file.write(chr(10))
                file.flush()
                temp.replace(SETTINGS)
            finally:
                temp.unlink(missing_ok=True)

    def read_settings(self):
        try:
            data = json.loads(SETTINGS.read_text())
            self.idle = max(0, int(data.get("idle_seconds", 300)))
            return data
        except (OSError, ValueError, TypeError):
            return {}

    def choose(self, key, reconnect=False):
        self.touch()
        self.probe += 1
        self.pending = self.last_error = None
        serial = self.probe
        options = self.read_settings().get(key, {})
        host = str(options.get("host", "")).strip()
        if not host:
            self.configure(key)
            return
        if self.active == key and self.window and not reconnect:
            self.status.set(NAMES[key] + " 正在显示")
            self.hide_menu()
            return
        if reconnect:
            self.status.set(f"{NAMES[key]} 正在切换到 {preferred_rate(options)} 帧")
        else:
            self.status.set("正在查找 " + NAMES[key])
        self.pending = key
        app = options.get("app", "Desktop")

        def probe():
            try:
                with socket.create_connection((host, 47989), timeout=2.5):
                    pass
                error = None
            except OSError:
                error = "未就绪，请检查主机是否已唤醒并运行 Sunshine"
            self.responses.put((serial, key, host, app, error))

        threading.Thread(target=probe, daemon=True).start()

    def close_dialog(self):
        if self.pair_child and self.pair_child.poll() is None:
            try:
                os.killpg(self.pair_child.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        self.pair_child = None
        if self.dialog:
            self.dialog.destroy()
            self.dialog = None
        self.touch()
        if not self.cover:
            self.edge.set_mode("edge")

    def configure(self, key="win"):
        self.close_dialog()
        self.hide_menu()
        self.edge.set_mode("off")
        self.touch()
        self.probe += 1
        self.pending = None
        dialog = self.dialog = tk.Toplevel(self.r, bg=BG)
        dialog.title("副屏配对")
        dialog.attributes("-topmost", True)
        dialog.geometry("660x785+80+100")
        dialog.protocol("WM_DELETE_WINDOW", self.close_dialog)
        label = tk.Label(dialog, text="主机地址与首次配对", bg=BG, fg="white", font=("sans-serif", 22))
        label.pack(anchor="w", padx=20, pady=15)
        tabs = tk.Frame(dialog, bg=BG)
        tabs.pack(fill="x", padx=15)
        address = tk.StringVar(value=self.read_settings().get(key, {}).get("host", ""))
        notice = tk.StringVar(value="在数字键盘上输入发送主机的局域网 IPv4 地址。")
        def btn(parent, label, fn):
            return tk.Button(parent, text=label, command=fn, font=("sans-serif", 17),
                             bg="#293642", fg="white", relief="flat", pady=6)
        for source, name in NAMES.items():
            b = btn(tabs, name, lambda source=source: self.configure(source))
            b.configure(bg=ACTIVE if source == key else "#293642")
            b.pack(side="left", expand=True, fill="x", padx=4)
        rate_row = tk.Frame(dialog, bg=BG)
        rate_row.pack(fill="x", padx=15)
        def change_rate(rate):
            self.set_rate(key, rate, notice)
            if self.dialog is dialog:
                self.mark_rate(pair_rates, preferred_rate(self.read_settings().get(key, {})))
        pair_rates = self.rate_choices(rate_row, change_rate)
        self.mark_rate(pair_rates, preferred_rate(self.read_settings().get(key, {})))
        tk.Entry(dialog, textvariable=address, font=("sans-serif", 23)).pack(fill="x", padx=19, pady=12)
        pad = tk.Frame(dialog, bg=BG)
        pad.pack(fill="x", padx=15)
        for i, digit in enumerate(["1", "2", "3", "4", "5", "6", "7", "8", "9", ".", "0", "退格"]):
            action = lambda digit=digit: address.set(address.get()[:-1] if digit == "退格" else address.get() + digit)
            btn(pad, digit, action).grid(row=i // 3, column=i % 3, sticky="nsew", padx=4, pady=4)
        for i in range(3):
            pad.columnconfigure(i, weight=1)
        def save():
            host = address.get().strip()
            try:
                ipaddress.IPv4Address(host)
            except ValueError:
                notice.set("请输入有效的 IPv4 地址，例如 192.0.2.20。")
                return None
            data = self.read_settings()
            data.setdefault(key, {})["host"] = host
            data[key].setdefault("app", "Desktop")
            self.write_settings(data)
            notice.set(NAMES[key] + " 地址已保存。")
            return host

        def pair():
            host = save()
            if not host:
                return
            if self.pair_child and self.pair_child.poll() is None:
                return
            pin = f"{secrets.randbelow(10000):04}"
            self.pair_child = subprocess.Popen(
                [str(HERE / "moonlight"), "pair", host, "--pin", pin],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL, start_new_session=True)
            notice.set(f"请在 {NAMES[key]} 的 Sunshine「PIN」页输入 {pin}，并填写设备名 Acer。")
            process = self.pair_child
            started = time.monotonic()
            def poll():
                if self.pair_child is not process or not self.dialog:
                    return
                rc = process.poll()
                if rc is None and time.monotonic() - started < 120:
                    dialog.after(400, poll)
                else:
                    if rc is None:
                        os.killpg(process.pid, signal.SIGTERM)
                    notice.set("配对完成，点「返回」后选择主机。" if rc == 0 else "配对未完成，请检查主机服务和 PIN 后再试。")
            dialog.after(400, poll)
        actions = tk.Frame(dialog, bg=BG)
        actions.pack(fill="x", padx=15, pady=12)
        for title, fn in [("清空", lambda: address.set("")), ("保存", save),
                          ("开始配对", pair), ("返回", self.close_dialog)]:
            btn(actions, title, fn).pack(side="left", padx=4, expand=True, fill="x")
        tk.Label(dialog, textvariable=notice, bg=BG, fg="white", wraplength=605,
                 font=("sans-serif", 16), justify="left").pack(anchor="w", padx=20)

    def stop(self):
        self.probe += 1
        self.pending = None
        if self.window and self.child and self.child.poll() is None:
            run("wmctrl", "-ic", self.window)
            try:
                self.child.wait(timeout=1.5)
            except subprocess.TimeoutExpired:
                pass
        if self.child and self.child.poll() is None:
            instance_file = LOG / "active-instance"
            try:
                instance = instance_file.read_text().strip()
                # IDs are written by flatpak to a newly truncated descriptor at launch.
                if instance.isdigit():
                    run("flatpak", "kill", instance)
            except OSError:
                pass
        if self.child and self.child.poll() is None:
            # Only terminate our local child processes. Never issue Moonlight's remote quit command.
            try:
                os.killpg(self.child.pid, signal.SIGTERM)
                self.child.wait(timeout=1.5)
            except subprocess.TimeoutExpired:
                os.killpg(self.child.pid, signal.SIGKILL)
                self.child.wait(timeout=2)
            except ProcessLookupError:
                pass
        self.child = self.window = self.active = None
        self.edge.set_video(None)
        self.point = None
        self.negotiated_fps = None
        for key in NAMES:
            self.buttons[key].configure(bg="#293642")

    def launch(self, key, host, app):
        self.stop()
        try:
            with (LOG / f"{key}.log").open("w") as log, (LOG / "active-instance").open("w") as holder:
                options = self.read_settings().get(key, {})
                codec = options.get("codec", "H.264")
                if codec not in ("H.264", "HEVC"):
                    codec = "H.264"
                self.fps = preferred_rate(options)
                self.child = subprocess.Popen(cli(host, app, codec, self.fps), stdout=log, stderr=log,
                                              start_new_session=True, stdin=subprocess.DEVNULL,
                                              env=dict(os.environ, ACER_INSTANCE_FD=str(holder.fileno())),
                                              pass_fds=(holder.fileno(),))
        except OSError:
            logging.exception("Could not start Moonlight")
            self.last_error = "receiver-start-failed"
            self.status.set("接收器启动失败")
            return
        self.active = key
        self.launch_time = time.monotonic()
        self.buttons[key].configure(bg=ACTIVE)
        self.standby.lower()
        self.status.set("连接 " + NAMES[key] + " 中")
        logging.info("Started local session for %s", key)

    def video_window(self):
        # Window title is set by Moonlight's SDL video window, not its Qt connection dialog.
        for row in run("wmctrl", "-lxG").splitlines():
            parts = row.split(None, 8)
            if len(parts) != 9:
                continue
            window, _, x, y, width, height, _, _, title = parts
            if title.lower().endswith(" - moonlight"):
                if (x, y, width, height) != ("0", "0", str(self.width), str(self.height)):
                    run("wmctrl", "-ir", window, "-b", "remove,fullscreen,maximized_vert")
                    run("wmctrl", "-ir", window, "-e", f"0,0,0,{self.width},{self.height}")
                if self.window != window:
                    logging.info("Selected SDL video window %s (previous %s)", window, self.window)
                    self.edge.set_video(window)
                return window
        return None

    def content_press(self, x, y):
        if not self.window or self.menu_open or self.dialog or self.cover:
            return
        scale = min(self.width / 1920, self.height / 1200)
        margin_x = (self.width - 1920 * scale) / 2
        margin_y = (self.height - 1200 * scale) / 2
        if margin_x <= x < self.width - margin_x and max(margin_y, EDGE_HEIGHT) <= y < self.height - margin_y:
            self.point = (x, y)

    def scroll(self, button):
        self.touch()
        if self.child:
            self.window = self.video_window()
        if not self.window:
            self.status.set("连接后可以滚动画面")
            return
        self.hide_menu()
        self.r.update_idletasks()
        x, y = self.point or (self.width // 2, self.height // 2)
        run("xdotool", "windowactivate", self.window, "mousemove", str(x), str(y),
            "sleep", "0.08", "click", "--repeat", "3", "--delay", "55", str(button))

    def blank(self):
        if self.cover:
            return
        self.close_dialog()
        self.hide_menu()
        self.edge.set_mode("off")
        self.stop()
        self.cover = tk.Toplevel(self.r, bg="black", cursor="none")
        self.cover.overrideredirect(True)
        self.cover.geometry(f"{self.width}x{self.height}+0+0")
        self.cover.wm_attributes("-topmost", True)
        self.cover.lift()
        self.cover.grab_set()
        self.cover.bind("<ButtonRelease-1>", self.wake)
        self.cover.bind("<KeyRelease>", self.wake)
        self.cover.focus_force()
        self.r.after(350, lambda: self.cover and run("xset", "dpms", "force", "off"))

    def wake(self, _event=None):
        if self.cover:
            run("xset", "dpms", "force", "on")
            self.cover.grab_release()
            self.cover.destroy()
            self.cover = None
        self.edge.set_mode("edge")
        self.touch()
        self.status.set("选择一台主机")

    def control(self, command):
        source = self.active or self.pending
        if command == "connect-mac":
            if self.active == "win" or self.pending == "win":
                return {"ok": False, "error": "windows-active"}
            if self.dialog:
                return {"ok": False, "error": "settings-open"}
            if not self.read_settings().get("mac", {}).get("host"):
                return {"ok": False, "error": "mac-unconfigured"}
            if self.cover:
                self.wake()
            if not source:
                self.choose("mac")
        elif command == "disconnect-mac":
            if source == "mac" and self.pending != "win":
                self.stop()
                self.last_error = None
                self.touch()
                self.status.set("选择一台主机")
        elif command != "status":
            return {"ok": False, "error": "unknown-command"}
        source = self.active or self.pending
        state = "blank" if self.cover else "idle"
        if source:
            state = "connecting"
            if self.window and self.child and self.child.poll() is None:
                if self.stream_rate() is not None:
                    state = "streaming"
        return {"ok": True, "state": state, "source": source, "busy": bool(source),
                "fps": self.negotiated_fps if state == "streaming" else None, "error": self.last_error}

    def tick(self):
        while not self.responses.empty():
            serial, key, host, app, error = self.responses.get()
            if serial == self.probe:
                self.pending = None
                if error:
                    self.last_error = "host-unreachable"
                    self.status.set(NAMES[key] + " " + error)
                else:
                    self.launch(key, host, app)
        if self.child and self.child.poll() is not None:
            self.last_error = "session-ended"
            logging.info("Local session for %s ended with %s", self.active, self.child.returncode)
            self.stop()
            self.touch()
            self.status.set("连接已结束，请检查配对和主机状态后重试")
        if self.child and time.monotonic() >= self.window_check:
            previous = self.window
            self.window = self.video_window()
            self.window_check = time.monotonic() + (3 if self.window else .4)
            if self.window and not previous:
                self.hide_menu()
                self.edge.raise_window()
                self.status.set(NAMES[self.active] + f" · 1920×1200 {self.fps} 帧")
            elif not self.window and time.monotonic() - self.launch_time > 25:
                self.last_error = "stream-timeout"
                self.stop()
                self.touch()
                self.status.set("连接未完成，请检查主机端配对和显示设置")
        if self.window:
            if not self.menu_open and not self.dialog and not self.cover:
                self.edge.raise_window()
        if self.menu_open:
            self.refresh_rates()
        if not self.cover and not self.dialog and not self.child and self.idle and time.monotonic() - self.last_touch >= self.idle:
            self.blank()
        self.r.after(400, self.tick)


if __name__ == "__main__":
    root = tk.Tk()
    panel = Receiver(root)
    root.protocol("WM_DELETE_WINDOW", lambda: None)
    try:
        root.mainloop()
    finally:
        panel.commands.close()
        panel.stop()
