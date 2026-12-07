"""pytest plugin: stub ``fcntl`` and ``resource`` on Windows so Home Assistant's test plugin loads.

Use with:  python -m pytest -p fcntl_shim tests/ha   (with tests/ha on PYTHONPATH)
On Linux this does nothing.
"""

import sys
import types

if sys.platform == "win32" and "fcntl" not in sys.modules:  # pragma: no cover
    _fcntl = types.ModuleType("fcntl")
    _fcntl.LOCK_EX = _fcntl.LOCK_NB = _fcntl.LOCK_UN = _fcntl.LOCK_SH = 0
    _fcntl.flock = lambda *a, **k: None
    _fcntl.fcntl = lambda *a, **k: 0
    sys.modules["fcntl"] = _fcntl
if sys.platform == "win32" and "resource" not in sys.modules:  # pragma: no cover
    _resource = types.ModuleType("resource")
    _resource.RLIMIT_NOFILE = 7
    _resource.RLIM_INFINITY = -1
    _resource.getrlimit = lambda *_: (8192, 8192)
    _resource.setrlimit = lambda *_: None
    sys.modules["resource"] = _resource



if sys.platform == "win32":  # pragma: no cover
    import socket

    _socketpair = socket.socketpair

    def _loopback_socketpair(*args, **kwargs):
        """Windows event loops build their self-pipe from a loopback socket pair.
        HA's test plugin blocks socket creation, so only this call gets the real
        socket class; every other socket stays blocked."""
        import pytest_socket

        guarded = socket.socket
        socket.socket = pytest_socket._true_socket  # noqa: SLF001
        try:
            return _socketpair(*args, **kwargs)
        finally:
            socket.socket = guarded

    socket.socketpair = _loopback_socketpair
