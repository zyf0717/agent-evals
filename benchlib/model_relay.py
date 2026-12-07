"""Expose a host HTTP model endpoint on Docker trial loopback."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
import time
from urllib.parse import urlsplit

LOOPBACK = "127.0.0.1"
BASE_URL = f"http://{LOOPBACK}:1234/v1"
RELAY_SCRIPT = Path(__file__).resolve().parents[1] / "scripts/halogen_relay.py"


def upstream(base_url):
    url = urlsplit(base_url)
    host = url.hostname
    if (url.scheme != "http" or url.path.rstrip("/") != "/v1" or not host
            or url.username is not None or url.query or url.fragment
            or not re.fullmatch(r"[a-zA-Z0-9._:-]+", host)):
        raise ValueError("model relay requires an HTTP endpoint ending in /v1")
    address = f"[{host}]" if ":" in host else host
    port = 80 if url.port is None else url.port
    return f"TCP:{address}:{port}"


def bind(source, target):
    return {"type": "bind", "source": str(source), "target": target, "read_only": True,
            "bind": {"create_host_path": False}}


def write_overlay(path, image, socket, *, main=None):
    service = "halogen-relay"
    services = {
        "main": {**(main or {}), "depends_on": {service: {"condition": "service_healthy"}}},
        service: {
            "image": image,
            "pull_policy": "never",
            "entrypoint": ["/usr/local/bin/python3", "-u", "/opt/halogen-relay.py"],
            "user": f"{os.getuid()}:{os.getgid()}",
            "read_only": True,
            "cap_drop": ["ALL"],
            "security_opt": ["no-new-privileges:true"],
            "volumes": [bind(RELAY_SCRIPT, "/opt/halogen-relay.py"), bind(socket, "/run/halogen.sock")],
            "healthcheck": {
                "test": ["CMD", "python3", "-c", "import urllib.request; "
                         f"urllib.request.urlopen('{BASE_URL}/models', timeout=3)"],
                "interval": "1s",
                "retries": 10,
            },
        },
    }
    path.write_text(json.dumps({"services": services}, indent=2) + "\n", encoding="utf-8")
    return path


@contextmanager
def listen(base_url):
    target = upstream(base_url)
    with TemporaryDirectory(prefix="agent-evals-relay-") as directory:
        socket = Path(directory) / "model.sock"
        with subprocess.Popen(["socat", f"UNIX-LISTEN:{socket},fork,mode=0600", target]) as relay:
            try:
                for _ in range(20):
                    if relay.poll() is not None:
                        break
                    if socket.is_socket():
                        yield socket
                        return
                    time.sleep(0.25)
                raise RuntimeError("model Unix-socket relay failed to start")
            finally:
                if relay.poll() is None:
                    relay.terminate()
                    try:
                        relay.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        relay.kill()
