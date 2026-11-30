"""Resolve the dedicated display again after macOS assigns a new display ID."""

import ctypes
import json
import re
import subprocess
import sys

from local_settings import base, config, cli, options

cg = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
cg.CGDisplayCopyDisplayMode.argtypes = [ctypes.c_uint32]
cg.CGDisplayCopyDisplayMode.restype = ctypes.c_void_p
for field in ("CGDisplayModeGetPixelWidth", "CGDisplayModeGetPixelHeight"):
    reader = getattr(cg, field)
    reader.argtypes = [ctypes.c_void_p]
    reader.restype = ctypes.c_size_t
cg.CGDisplayModeRelease.argtypes = [ctypes.c_void_p]
display_uuid = options["display_uuid"].upper()
display_name = options["display_name"]
native_size = tuple(options["native_size"])
mode_name = "x".join(map(str, native_size))


def read_id(restore_mode=False):
    try:
        result = subprocess.check_output(
            [
                cli,
                "get",
                "-objectType=display",
                f"-name={display_name}",
                "-identifiers",
            ],
            timeout=8,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        record = json.loads(result)
        if record.get("UUID", "").upper() != display_uuid:
            return None
        screen = int(record["displayID"])
        if (
            not screen
            or not cg.CGDisplayIsOnline(screen)
            or not cg.CGDisplayIsActive(screen)
            or cg.CGDisplayIsMain(screen)
            or cg.CGDisplayIsInMirrorSet(screen)
        ):
            return None
        mode = cg.CGDisplayCopyDisplayMode(screen)
        if not mode:
            return None
        try:
            pixels = (
                cg.CGDisplayModeGetPixelWidth(mode),
                cg.CGDisplayModeGetPixelHeight(mode),
            )
        finally:
            cg.CGDisplayModeRelease(mode)
        logical = (cg.CGDisplayPixelsWide(screen), cg.CGDisplayPixelsHigh(screen))
        if pixels != native_size or logical != native_size:
            if restore_mode:
                subprocess.run(
                    [
                        cli,
                        "set",
                        "-objectType=display",
                        f"-UUID={display_uuid}",
                        f"-resolution={mode_name}",
                        "-hiDPI=off",
                    ],
                    timeout=5,
                    check=True,
                )
            return None
        return screen
    except (subprocess.SubprocessError, ValueError, KeyError, TypeError, OSError):
        return None


def selected_id(text):
    match = re.search(r"(?m)^output_name\s*=\s*(\d+)\s*$", text)
    return int(match[1]) if match else None


def verify():
    screen = read_id()
    if screen is None or selected_id(config.read_text()) != screen:
        raise RuntimeError(f"未找到由 Sunshine 单独采集的 {mode_name} 扩展屏。")
    return screen


if __name__ == "__main__":
    if sys.argv[1:] == ["check"]:
        print(f"Validated independent {mode_name} display ID {verify()}")
    else:
        from control import main

        main(sys.argv[1:])
