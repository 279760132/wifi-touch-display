"""One request per same-user local connection; Tk owns all receiver state."""
import json
import os
from pathlib import Path
import socket
import stat
import struct
import tkinter as tk


def socket_path():
    return Path("/run/user") / str(os.getuid()) / "acer-screen-control.sock"


class ControlSocket:
    def __init__(self, root, handle):
        self.root = root
        self.handle = handle
        self.path = socket_path()
        self.clients = {}
        if self.path.exists():
            metadata = self.path.lstat()
            if metadata.st_uid != os.getuid() or not stat.S_ISSOCK(metadata.st_mode):
                raise RuntimeError("Unexpected object at the receiver control path")
            with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as probe:
                try:
                    probe.connect(str(self.path))
                except ConnectionRefusedError:
                    self.path.unlink()
                else:
                    raise RuntimeError("Another receiver already owns the control socket")
        self.listener = socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        self.listener.bind(str(self.path))
        self.path.chmod(0o600)
        self.listener.listen(5)
        self.listener.setblocking(False)
        root.createfilehandler(self.listener, tk.READABLE, self.accept)

    def accept(self, _listener, _flags):
        peer, _ = self.listener.accept()
        credentials = peer.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
        if struct.unpack("3i", credentials)[1] != os.getuid():
            peer.close()
            return
        peer.setblocking(False)
        self.clients[peer] = self.root.after(1800, self.finish, peer)
        self.root.createfilehandler(peer, tk.READABLE, self.request)

    def request(self, peer, _flags):
        try:
            payload = peer.recv(64)
            if payload:
                reply = self.handle(payload.decode("ascii", "replace").strip())
                peer.send(json.dumps(reply, separators=(",", ":")).encode())
        except OSError:
            pass
        finally:
            self.finish(peer)

    def finish(self, peer):
        timer = self.clients.pop(peer, None)
        if timer:
            self.root.after_cancel(timer)
        self.root.deletefilehandler(peer)
        peer.close()

    def close(self):
        for peer in list(self.clients):
            self.finish(peer)
        self.root.deletefilehandler(self.listener)
        self.listener.close()
        self.path.unlink(missing_ok=True)
