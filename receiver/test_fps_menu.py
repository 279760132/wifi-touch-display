"""Check the offline and duplicate-request cases with a private settings file."""
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

base = Path(__file__).resolve().parent
sys.path.insert(0, str(base))
with tempfile.TemporaryDirectory() as log_home:
    with patch.object(Path, "home", return_value=Path(log_home)):
        import receiver


class Notice:
    def set(self, message):
        self.value = message

with tempfile.TemporaryDirectory() as directory:
    path = receiver.SETTINGS = Path(directory) / "settings.json"
    baseline = {"mac":{"host":"192.0.2.1"}, "win":{"host":""}, "idle_seconds": 300}
    path.write_text(json.dumps(baseline))
    path.chmod(0o600)
    p = receiver.Receiver.__new__(receiver.Receiver)
    p.status = Notice()
    p.touch = lambda: None
    p.active = p.pending = p.child = p.dialog = None
    p.set_rate("win", 60)
    saved = json.loads(path.read_text())
    assert saved["win"] == {"host":"", "fps":60} and saved["mac"] == baseline["mac"]
    p.set_rate("mac", 60)
    p.set_rate("win", 30)
    assert json.loads(path.read_text()) == {"mac":{"host":"192.0.2.1","fps":60}, "win":{"host":"","fps":30}, "idle_seconds":300}
    assert path.stat().st_mode & 0o777 == 0o600
    p.active, p.child, p.stream_rate, p.refresh_rates = "mac", object(), lambda: 60, lambda: None
    requests = []
    def choose(key, reconnect=False):
        requests.append((key, reconnect))
        p.pending = key
    p.choose = choose
    p.set_rate("mac", 60)
    assert not requests
    p.set_rate("mac", 30)
    p.set_rate("mac", 30)
    assert requests == [("mac", True)]
    assert json.loads(path.read_text())["mac"]["fps"] == 30
    path.unlink()
    p.active = p.pending = None
    p.set_rate("win", 60)
    assert json.loads(path.read_text()) == {"win":{"fps":60}}
    assert path.stat().st_mode & 0o777 == 0o600
    print("Unconfigured Windows preset, per-host memory, duplicate selection, active reconnect, first-create 0600 passed")
