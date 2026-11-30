"""The installer generates this machine's values next to the installed scripts."""

import json
from pathlib import Path

base = Path(__file__).resolve().parent
options = json.loads((base / "settings.json").read_text())
cli = options["betterdisplay_cli"]
config = base / "sunshine.conf"
