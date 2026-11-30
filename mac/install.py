"""Install an isolated, per-user Sunshine profile after reading a local JSON configuration."""

import argparse
import ipaddress
import json
import os
import plistlib
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

SOURCE = Path(__file__).resolve().parent
DEST = Path.home() / ".config" / "companion-screen-mac"
LABEL = "local.companion-screen.host"
PYTHON = "/usr/bin/python3"


def validate(data):
    for key in (
        "display_name",
        "host_name",
        "network_interface",
        "sender_ipv4",
        "receiver_ssh_host",
        "receiver_command",
        "known_hosts",
        "sunshine_app",
        "betterdisplay_app",
        "betterdisplay_cli",
    ):
        if (
            not isinstance(data.get(key), str)
            or not data[key].strip()
            or any(ord(ch) < 32 for ch in data[key])
        ):
            raise ValueError("Missing or invalid " + key)
    size = data.get("native_size")
    if (
        not isinstance(size, list)
        or len(size) != 2
        or any(type(n) is not int or not 0 < n <= 16384 for n in size)
    ):
        raise ValueError("native_size must contain two positive pixel dimensions")
    if (
        type(data.get("bitrate_kbps")) is not int
        or not 100 <= data["bitrate_kbps"] <= 500000
    ):
        raise ValueError("Invalid bitrate_kbps")
    ip = ipaddress.IPv4Address(data["sender_ipv4"])
    if (
        ip.is_unspecified
        or ip.is_loopback
        or ip.is_multicast
        or ip in ipaddress.ip_network("192.0.2.0/24")
    ):
        raise ValueError("Replace sender_ipv4 with the address on your trusted LAN")
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9.:-]*", data["network_interface"]):
        raise ValueError("Invalid network_interface")
    if not re.fullmatch(
        r"(?:[A-Za-z0-9_][A-Za-z0-9_.-]*@)?[A-Za-z0-9][A-Za-z0-9_.-]*",
        data["receiver_ssh_host"],
    ):
        raise ValueError("Use a trusted SSH alias, hostname or user@hostname")
    if data["receiver_command"].startswith(("~", "-")):
        raise ValueError(
            "Use an absolute receiver_command or a path relative to the remote home directory"
        )
    if any(ch in data["host_name"] for ch in "#="):
        raise ValueError("host_name must be usable as a Sunshine setting")
    return data


def probe(data):
    for field in ("sunshine_app", "betterdisplay_app", "known_hosts"):
        data[field] = str(Path(data[field]).expanduser().resolve(strict=True))
    cli = shutil.which(data["betterdisplay_cli"])
    if not cli:
        raise ValueError("betterdisplaycli not found; supply its absolute path")
    data["betterdisplay_cli"] = cli
    if not (Path(data["sunshine_app"]) / "Contents/MacOS/Sunshine").is_file():
        raise ValueError("Cannot locate the selected Sunshine executable")
    local_ip = subprocess.check_output(
        ["/usr/sbin/ipconfig", "getifaddr", data["network_interface"]], text=True
    ).strip()
    if local_ip != data["sender_ipv4"]:
        raise ValueError("The selected interface does not currently own sender_ipv4")
    info = json.loads(
        subprocess.check_output(
            [
                cli,
                "get",
                "-objectType=virtualScreen",
                "-name=" + data["display_name"],
                "-identifiers",
            ],
            text=True,
        )
    )
    if (
        not isinstance(info, dict)
        or info.get("deviceType") != "VirtualScreen"
        or info.get("name") != data["display_name"]
    ):
        raise ValueError(
            "Create and connect exactly one virtual screen with the configured name"
        )
    data["display_uuid"] = str(uuid.UUID(info["UUID"])).upper()
    data["display_serial"] = str(info["serial"])
    display_id = int(info["displayID"])
    if not data["display_serial"].isdigit() or display_id <= 0:
        raise ValueError("The virtual screen does not have a usable identity")
    return display_id


def profile(data, display_id):
    choices = {
        "sunshine_name": data["host_name"],
        "output_name": display_id,
        "bind_address": data["sender_ipv4"],
        "address_family": "ipv4",
        "origin_web_ui_allowed": "pc",
        "upnp": "disabled",
        "keyboard": "enabled",
        "mouse": "enabled",
        "controller": "disabled",
        "stream_audio": "disabled",
        "encoder": "videotoolbox",
        "hevc_mode": 1,
        "av1_mode": 1,
        "max_bitrate": data["bitrate_kbps"],
        "file_apps": DEST / "apps.json",
        "file_state": DEST / "sunshine_state.json",
        "credentials_file": DEST / "sunshine_state.json",
        "log_path": DEST / "sunshine.log",
        "cert": DEST / "credentials/cacert.pem",
        "pkey": DEST / "credentials/cakey.pem",
    }
    return "".join(f"{name} = {value}\n" for name, value in choices.items())


def install(data, display_id, login):
    agent = Path.home() / "Library/LaunchAgents" / (LABEL + ".plist")
    if DEST.exists() or (login and agent.exists()):
        raise ValueError(
            "An installation already exists; preserve its settings and pairing files before replacing it"
        )
    old_umask = os.umask(0o077)
    try:
        DEST.parent.mkdir(exist_ok=True, parents=True)
        # Prepare everything privately and rename it only after the display guard and app compilation succeed.
        with tempfile.TemporaryDirectory(
            dir=DEST.parent, prefix=".companion-install-"
        ) as tmp:
            staged = Path(tmp) / "profile"
            staged.mkdir()
            (staged / "credentials").mkdir()
            for name in ("display.py", "control.py", "local_settings.py"):
                shutil.copyfile(SOURCE / name, staged / name)
            (staged / "settings.json").write_text(json.dumps(data, indent=2) + "\n")
            (staged / "sunshine.conf").write_text(profile(data, display_id))
            prep = shlex.join([PYTHON, str(DEST / "display.py"), "check"])
            (staged / "apps.json").write_text(
                json.dumps(
                    {
                        "env": {},
                        "apps": [
                            {
                                "name": "Desktop",
                                "image-path": "desktop.png",
                                "prep-cmd": [{"do": prep, "undo": ""}],
                            }
                        ],
                    },
                    indent=2,
                )
                + "\n"
            )
            subprocess.run([PYTHON, str(staged / "display.py"), "check"], check=True)
            app = staged / "Companion Screen.app"
            subprocess.run(
                [
                    "/usr/bin/osacompile",
                    "-o",
                    str(app),
                    str(SOURCE / "control.applescript"),
                ],
                check=True,
            )
            info = app / "Contents/Info.plist"
            metadata = plistlib.loads(info.read_bytes())
            metadata["CFBundleIdentifier"] = "local.companion-screen.control"
            metadata["NSLocalNetworkUsageDescription"] = (
                "Control your paired display receiver on the local network."
            )
            info.write_bytes(plistlib.dumps(metadata))
            subprocess.run(["/usr/bin/codesign", "-f", "-s", "-", str(app)], check=True)
            subprocess.run(
                ["/usr/bin/codesign", "--verify", "--strict", str(app)], check=True
            )
            staged.rename(DEST)
        if login:
            agent.parent.mkdir(parents=True, exist_ok=True)
            with agent.open("xb") as f:
                plistlib.dump(
                    {
                        "Label": LABEL,
                        "ProgramArguments": [PYTHON, str(DEST / "display.py"), "start"],
                        "RunAtLoad": True,
                        "LimitLoadToSessionType": "Aqua",
                        "StandardErrorPath": str(DEST / "login.log"),
                    },
                    f,
                )
            subprocess.run(
                ["/bin/launchctl", "bootstrap", f"gui/{os.getuid()}", str(agent)],
                check=True,
            )
    finally:
        os.umask(old_umask)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("settings", type=Path)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Validate current configuration and display without installing",
    )
    parser.add_argument(
        "--login",
        action="store_true",
        help="Install a per-user LaunchAgent and start the host at login",
    )
    args = parser.parse_args()
    try:
        data = validate(json.loads(args.settings.read_text()))
        current = probe(data)
        if args.check:
            print(
                "Configuration and virtual-display identity resolved. The installation also verifies the current native resolution and independent display role."
            )
        else:
            install(data, current, args.login)
            print(
                f"Installed in {DEST}. Open the dedicated Sunshine web UI and complete local pairing as described in README.md."
            )
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
