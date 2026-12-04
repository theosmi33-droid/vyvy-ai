"""Functions the isolation tests call in the child. They do nothing a product would call."""

from __future__ import annotations

import os
import socket


def echo(value=None):
    return {"value": value}


def environment():
    return {"keys": sorted(os.environ), "cwd_is_empty": os.listdir(".") == []}


def spin(seconds=1000):
    import time

    end = time.monotonic() + seconds
    while time.monotonic() < end:
        sum(range(10000))
    return {}


def sleep(seconds=1000):
    import time

    time.sleep(seconds)
    return {}


def hog(megabytes=4000):
    block = bytearray(megabytes * 1024 * 1024)
    return {"size": len(block)}


def connect(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=2):
            return {"connected": True}
    except OSError as exc:
        return {"connected": False, "error": type(exc).__name__}


def write_big(megabytes=64):
    with open("big.bin", "wb") as fh:
        fh.write(b"\0" * (megabytes * 1024 * 1024))
    return {}


def flood(megabytes=8):
    return {"data": "x" * (megabytes * 1024 * 1024)}


def write_outside(path):
    try:
        with open(path, "w") as fh:
            fh.write("x")
        return {"written": True}
    except OSError as exc:
        return {"written": False, "error": type(exc).__name__}


def read_path(path):
    """Try to read a file; the kind of error is the answer."""
    try:
        with open(path, "rb") as fh:
            return {"read": True, "bytes": len(fh.read(64))}
    except OSError as exc:
        return {"read": False, "error": type(exc).__name__}


def write_path(path):
    try:
        with open(path, "wb") as fh:
            fh.write(b"x")
        return {"written": True}
    except OSError as exc:
        return {"written": False, "error": type(exc).__name__}


def list_dir(path):
    try:
        return {"listed": True, "entries": len(os.listdir(path))}
    except OSError as exc:
        return {"listed": False, "error": type(exc).__name__}
