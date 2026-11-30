"""Local controls for a virtual display, its dedicated Sunshine host and its paired receiver."""

import ctypes as c
import fcntl
import json
import os
import re
import signal
import shlex
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from display import cg, display_uuid, mode_name, read_id, selected_id, verify
from local_settings import base, cli, config, options

STATE = base / "display-state.json"
VIRTUAL = [
    "-objectType=virtualScreen",
    "-serial=" + options["display_serial"],
    "-name=" + options["display_name"],
]
SUNSHINE = options["sunshine_app"]
SUNSHINE_BIN = SUNSHINE + "/Contents/MacOS/Sunshine"
SENDER = options["sender_ipv4"]
SSH = [
    "/usr/bin/ssh",
    "-T",
    "-o",
    "BatchMode=yes",
    "-o",
    "ConnectTimeout=3",
    "-o",
    "StrictHostKeyChecking=yes",
    "-o",
    "GlobalKnownHostsFile=/dev/null",
    "-o",
    "UserKnownHostsFile=" + options["known_hosts"],
    "--",
    options["receiver_ssh_host"],
    "exec " + shlex.quote(options["receiver_command"]),
]


class Point(c.Structure):
    _fields_ = [("x", c.c_double), ("y", c.c_double)]


class Size(c.Structure):
    _fields_ = [("width", c.c_double), ("height", c.c_double)]


class Rect(c.Structure):
    _fields_ = [("origin", Point), ("size", Size)]


cg.CGDisplayBounds.argtypes = [c.c_uint32]
cg.CGDisplayBounds.restype = Rect


def output(args, timeout=7):
    return subprocess.check_output(
        args, text=True, timeout=timeout, stderr=subprocess.DEVNULL
    ).strip()


def run(args, timeout=7):
    subprocess.run(
        args,
        check=True,
        timeout=timeout,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def atomic_write(path, text):
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as out:
        out.write(text)
        temporary = out.name
    os.replace(temporary, path)


def save(state):
    atomic_write(STATE, json.dumps(state) + "\n")


def identifiers(display):
    return json.loads(
        output([cli, "get", "-objectType=display", display, "-identifiers"])
    )


def screen_id():
    info = json.loads(output([cli, "get", *VIRTUAL, "-identifiers"]))
    identifier = str(info.get("displayID", ""))
    return int(identifier) if identifier.isdecimal() else 0


def connected():
    return output([cli, "get", *VIRTUAL, "-connected"]) == "on"


def virtual(on):
    if connected() != on:
        run([cli, "set", *VIRTUAL, "-connected=" + ("on" if on else "off")])
    for _ in range(30):
        if connected() == on:
            return
        time.sleep(0.15)
    raise RuntimeError("BetterDisplay 未能切换 接收屏 虚拟屏。")


def topology():
    main = cg.CGMainDisplayID()
    main_uuid = identifiers(f"-displayID={main}")["UUID"]
    bounds = cg.CGDisplayBounds(main)
    return {
        "main": main_uuid,
        "main_size": [int(bounds.size.width), int(bounds.size.height)],
    }


def remember(state):
    acer = read_id()
    if acer:
        bounds = cg.CGDisplayBounds(acer)
        state["layout"] = {
            **topology(),
            "origin": [int(bounds.origin.x), int(bounds.origin.y)],
        }


def ok(code):
    if code:
        raise RuntimeError(f"macOS 无法还原扩展显示排列（{code}）。")


def restore(layout, before):
    # Replay only a snapshot of this display taken on disconnect, for the same current main monitor.
    # Changes made in Displays while already connected are never overridden.
    if (
        layout is None
        or before["main"] != layout["main"]
        or before["main_size"] != layout["main_size"]
    ):
        return
    physical = int(identifiers("-UUID=" + before["main"])["displayID"])
    acer = screen_id()
    if (
        not acer
        or not cg.CGDisplayIsOnline(physical)
        or not cg.CGDisplayIsOnline(acer)
        or identifiers(f"-displayID={acer}")["UUID"] != display_uuid
    ):
        raise RuntimeError("显示器正在重新连接，请稍等片刻后再连接。")
    target = tuple(layout["origin"])
    bounds = cg.CGDisplayBounds(acer)
    mirrored = cg.CGDisplayIsInMirrorSet(acer)
    if (
        cg.CGDisplayIsMain(physical)
        and not mirrored
        and (bounds.origin.x, bounds.origin.y) == target
    ):
        return
    if not mirrored and not cg.CGDisplayIsMain(physical):
        raise RuntimeError("当前主显示器已更改，请在系统显示设置中确认扩展屏排列。")
    txn = c.c_void_p()
    ok(cg.CGBeginDisplayConfiguration(c.byref(txn)))
    try:
        for monitor in (physical, acer):
            if cg.CGDisplayMirrorsDisplay(monitor):
                ok(cg.CGConfigureDisplayMirrorOfDisplay(txn, monitor, 0))
        if mirrored:
            ok(cg.CGConfigureDisplayOrigin(txn, physical, 0, 0))
        ok(cg.CGConfigureDisplayOrigin(txn, acer, *target))
    except BaseException:
        cg.CGCancelDisplayConfiguration(txn)
        raise
    ok(cg.CGCompleteDisplayConfiguration(txn, 2))


def host_pid():
    p = subprocess.run(
        ["/usr/bin/pgrep", "-x", "Sunshine"], capture_output=True, text=True
    )
    matches = []
    for line in p.stdout.splitlines():
        try:
            executable = output(["/bin/ps", "-p", line, "-o", "comm="])
            if executable == SUNSHINE_BIN:
                args = output(["/bin/ps", "-ww", "-p", line, "-o", "args="])
                if not args.endswith(" " + str(config)):
                    raise RuntimeError(
                        "检测到另一个 Sunshine 配置正在运行，请先退出该实例。"
                    )
                matches.append(int(line))
        except subprocess.CalledProcessError:
            pass
    if len(matches) > 1:
        raise RuntimeError("系统中存在多个 Sunshine 进程，请先检查。")
    return matches[0] if matches else None


def stop_host():
    pid = host_pid()
    if not pid:
        return
    os.kill(pid, signal.SIGTERM)
    # Sunshine's own session shutdown watchdog fires after ten seconds. Let it finish
    # cleaning up before checking whether this specific, previously verified PID is wedged.
    deadline = time.monotonic() + 18
    while time.monotonic() < deadline:
        if host_pid() != pid:
            return
        time.sleep(0.25)
    if host_pid() == pid:
        os.kill(pid, signal.SIGKILL)
        for _ in range(12):
            if host_pid() != pid:
                return
            time.sleep(0.25)
    raise RuntimeError("Sunshine 未在预期时间内结束。")


def network_ready():
    p = subprocess.run(
        ["/usr/sbin/ipconfig", "getifaddr", options["network_interface"]],
        capture_output=True,
        text=True,
    )
    return p.stdout.strip() == SENDER


def host_ready():
    try:
        with socket.create_connection((SENDER, 47989), timeout=0.4):
            return True
    except OSError:
        return False


def open_display_manager():
    run(["/usr/bin/open", "-g", "-a", options["betterdisplay_app"]])
    for _ in range(25):
        try:
            connected()
            return
        except subprocess.SubprocessError:
            time.sleep(0.2)
    raise RuntimeError("BetterDisplay 尚未准备就绪，请稍后重试。")


def prepare(state):
    before = None
    if not connected():
        before = topology()
        virtual(True)
        observed = None
        for _ in range(35):
            try:
                current = screen_id()
                if current and current == observed and cg.CGDisplayIsOnline(current):
                    break
                observed = current
            except (ValueError, subprocess.SubprocessError):
                pass
            time.sleep(0.2)
        else:
            raise RuntimeError("macOS 尚未识别 接收屏 虚拟屏，请稍后重试。")
        restore(state.get("layout"), before)
    for i in range(30):
        target = read_id(restore_mode=i in (0, 6, 15))
        if target:
            break
        if before and i in (5, 12) and cg.CGDisplayIsInMirrorSet(screen_id()):
            restore(state.get("layout"), before)
        time.sleep(0.25)
    else:
        raise RuntimeError(
            f"未找到独立的接收屏 {mode_name} 扩展屏，请在 Mac 系统显示设置检查扩展模式。"
        )
    text = config.read_text()
    current = selected_id(text)
    if current is None or ("sunshine_name = " + options["host_name"]) not in text:
        raise RuntimeError("Sunshine 配置缺少 接收屏专用输出。")
    if current != target:
        stop_host()
        atomic_write(
            config,
            re.sub(
                r"(?m)^output_name\s*=\s*\d+[ \t]*$", f"output_name = {target}", text
            ),
        )
    if host_pid() and not host_ready():
        for _ in range(12):
            if host_ready() or not host_pid():
                break
            time.sleep(0.25)
        if host_pid() and not host_ready():
            stop_host()
    if not host_pid():
        run(["/usr/bin/open", "-g", "-a", SUNSHINE, "--args", str(config)])
    for _ in range(40):
        if host_ready():
            verify()
            return
        time.sleep(0.25)
    raise RuntimeError("Sunshine 尚未在家庭地址就绪。")


def receiver(command):
    try:
        p = subprocess.run(SSH + [command], capture_output=True, timeout=8, text=True)
        response = json.loads(p.stdout)
    except (ValueError, OSError, subprocess.TimeoutExpired):
        raise RuntimeError(
            "联系不到 接收屏 接收器，请确认它已开机并连上家庭网络。"
        ) from None
    if not response.get("ok") or p.returncode:
        if response.get("error") == "windows-active":
            raise RuntimeError("接收屏 正在显示 Windows，请先在 接收屏 上切回 Mac。")
        raise RuntimeError(
            "接收屏 未能执行操作：" + str(response.get("error", "请稍后重试。"))
        )
    return response


def disconnect(state):
    open_display_manager()
    remember(state)
    state["enabled"] = False
    save(state)
    warning = ""
    try:
        receiver("disconnect-mac")
    except RuntimeError as exc:
        warning = " " + str(exc)
    stop_host()
    virtual(False)
    # A long-lived CoreGraphics connection can retain the previous online list after unplug.
    # Ask a fresh WindowServer client whether the target is still an active extended desktop.
    for _ in range(16):
        result = subprocess.run(
            ["/usr/bin/python3", str(base / "control.py"), "offline-check"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
        if result.returncode == 0:
            break
        time.sleep(0.15)
    else:
        raise RuntimeError("虚拟屏尚未从 macOS 显示列表移除。")
    print("已断开接收屏 副屏，Mac 桌面已收回。" + warning)


def connect(state):
    if not network_ready():
        raise RuntimeError("请先把 Mac 连回家庭 Wi-Fi。")
    result = receiver("status")
    if result.get("source") == "win" and result.get("state") in (
        "connecting",
        "streaming",
    ):
        raise RuntimeError("接收屏 正在显示 Windows，请先在 接收屏 上切回 Mac。")
    open_display_manager()
    was_connected = connected()
    try:
        prepare(state)
        receiver("connect-mac")
        for _ in range(20):
            result = receiver("status")
            if result.get("source") == "mac" and result.get("state") == "streaming":
                verify()
                break
            time.sleep(0.5)
        else:
            raise RuntimeError("接收屏 未确认收到画面。请检查两台设备的 Wi-Fi 后重试。")
    except Exception:
        if not was_connected:
            try:
                receiver("disconnect-mac")
            except RuntimeError:
                pass
            stop_host()
            virtual(False)
        raise
    state["enabled"] = True
    remember(state)
    save(state)
    print(f"已连接接收屏，正在显示 {mode_name} 扩展桌面。")


def action(command):
    state = json.loads(STATE.read_text()) if STATE.exists() else {"enabled": True}
    if command == "status":
        if not read_id():
            print("Mac 当前未连接接收屏 扩展屏。")
            return
        try:
            panel = receiver("status") if network_ready() else {}
        except RuntimeError:
            panel = {}
        if panel.get("source") == "mac" and panel.get("state") == "streaming":
            print("已连接，接收屏 正在显示 Mac 扩展桌面。")
        elif panel.get("source") == "win":
            print("Mac 扩展屏已启用，接收屏 当前正在使用 Windows。")
        else:
            print("Mac 扩展屏已启用，接收屏 暂未确认正在显示 Mac。")
    elif command == "disconnect":
        disconnect(state)
    elif command == "connect":
        connect(state)
    elif command == "start" and state.get("enabled", True):
        for _ in range(20):
            if network_ready():
                open_display_manager()
                prepare(state)
                break
            time.sleep(1)


def main(args):
    if len(args) != 1 or args[0] not in ("start", "connect", "disconnect", "status"):
        raise SystemExit("Usage: display.py check|start|connect|disconnect|status")
    try:
        if args[0] == "status":
            return action("status")
        with (base / "control.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise RuntimeError(
                    "另一项 接收屏 显示操作正在进行，请稍后重试。"
                ) from None
            action(args[0])
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as exc:
        raise SystemExit(str(exc)) from None


if __name__ == "__main__" and sys.argv[1:] == ["offline-check"]:
    if connected():
        raise SystemExit(1)
    ids = (c.c_uint32 * 32)()
    count = c.c_uint32()
    if cg.CGGetOnlineDisplayList(32, ids, c.byref(count)):
        raise SystemExit(2)
    for display in ids[: count.value]:
        if identifiers(f"-displayID={display}").get("UUID") == display_uuid:
            raise SystemExit(1)
