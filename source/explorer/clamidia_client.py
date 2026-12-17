"""Control the supplied Linux Chondria helper using its local JSON socket."""

from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import socket
import stat
import subprocess
import sys
import time
from urllib.request import urlopen

from home_pins import atomic

BINARY = Path("/opt/sourapple/clamidia/chondria")
ROUTER = BINARY.parent / "iproute/bin"
SOCKET = Path("/run/app.chondria.sock")
PROFILE = Path("/opt/muos/config/sourapple/clamidia-license")
RUN = Path("/run/sourapple-clamidia")
QUICK = RUN / "quick.txt"
STATE = Path("/var/lib/chondria")
TUN = Path("/dev/net/tun")
MAX_FRAME = 65535
LICENSE = re.compile(r"chondria://[A-Za-z0-9_-]{20,1024}\Z")
ENV = dict(os.environ, PATH=f"{ROUTER}:/usr/sbin:/usr/bin:/sbin:/bin:/opt/muos/bin")
for name in ("LD_PRELOAD", "LD_LIBRARY_PATH"):
    ENV.pop(name, None)


class Problem(RuntimeError):
    pass


def configured():
    return PROFILE.is_file()


def provision(stream):
    license_code = stream.readline(2049).strip()
    if not LICENSE.fullmatch(license_code):
        raise Problem("The license format is incorrect.")
    atomic(PROFILE, license_code + "\n")
    PROFILE.chmod(0o600)


@contextmanager
def transaction():
    RUN.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (RUN / "operation.lock").open("a") as guard:
        try:
            fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Problem("A VPN operation is already running.") from None
        yield


def checked_socket():
    info = SOCKET.lstat()
    if not stat.S_ISSOCK(info.st_mode) or info.st_uid != 0:
        raise Problem("The Chondria control socket has an unexpected owner or type.")
    if info.st_mode & 0o077:
        SOCKET.chmod(0o600)


def read_frame(stream):
    raw = stream.readline(MAX_FRAME + 1)
    if len(raw) > MAX_FRAME or not raw.endswith(b"\n"):
        raise Problem("Chondria returned an incomplete status.")
    try:
        state = json.loads(raw)
    except (ValueError, UnicodeError):
        raise Problem("Chondria returned unreadable status.") from None
    if (not isinstance(state, dict) or not isinstance(state.get("on"), bool)
            or not isinstance(state.get("code"), str)
            or not isinstance(state.get("apps"), dict) or not isinstance(state.get("sites"), dict)):
        raise Problem("This helper returned an unsupported status.")
    return state


def talk(enabled=None, license_code=None):
    checked_socket()
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.settimeout(5)
        client.connect(os.fspath(SOCKET))
        with client.makefile("rb") as stream:
            state = read_frame(stream)
            if enabled is None:
                return state
            code = state["code"] if license_code is None else license_code
            if state["on"] == enabled and state["code"] == code:
                return state
            desired = {"on": enabled, "code": code, "apps": state["apps"], "sites": state["sites"]}
            frame = json.dumps(desired, separators=(",", ":")).encode() + b"\n"
            if len(frame) > MAX_FRAME:
                raise Problem("The helper's routing profile is too large.")
            client.sendall(frame)
            deadline = time.monotonic() + 18
            while (remaining := deadline - time.monotonic()) > 0:
                client.settimeout(remaining)
                reply = read_frame(stream)
                if reply.get("problem"):
                    raise Problem("Chondria rejected the connection request.")
                if all(reply[key] == desired[key] for key in desired):
                    return reply
            raise Problem("Chondria did not confirm the connection.")


def safe_status():
    if not BINARY.is_file():
        return {"label": "Helper missing", "on": False, "detail": "Install the Linux ARM64 helper."}
    if not configured():
        return {"label": "Setup required", "on": False, "detail": "Add your license to start treatment."}
    try:
        state = talk()
    except (FileNotFoundError, ConnectionRefusedError):
        return {"label": "Disconnected", "on": False, "detail": "Chondria profile ready"}
    except (OSError, Problem):
        return {"label": "Status unavailable", "on": False, "detail": "The local helper did not answer."}
    active = state["on"]
    connected = False
    detail = "Chondria profile ready"
    if active:
        detail = "The VPN tunnel is not routing traffic."
        try:
            connected = "chondria" in tunnel_devices() and route_device() == "chondria"
        except (OSError, subprocess.SubprocessError):
            pass
        if connected:
            detail = "Check for Symptoms to verify internet access."
    return {"label": "Connected" if connected else "Disconnected", "on": active, "detail": detail}


def ensure_tun():
    if not TUN.exists():
        try:
            subprocess.run(["modprobe", "tun"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           env=ENV, timeout=3, check=False)
        except (OSError, subprocess.TimeoutExpired):
            pass
    try:
        if not stat.S_ISCHR(TUN.stat().st_mode):
            raise OSError
    except OSError:
        raise Problem("This firmware has no usable /dev/net/tun device.") from None


def start_helper():
    try:
        talk()
        return
    except (FileNotFoundError, ConnectionRefusedError):
        pass
    if not BINARY.is_file():
        raise Problem("The Linux ARM64 helper is missing.")
    if not (ROUTER / "ip").is_file():
        raise Problem("Clamidia's iproute2 tools are missing.")
    ensure_tun()
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    STATE.chmod(0o700)
    process = subprocess.Popen([os.fspath(BINARY), "serve", "0"], env=ENV, start_new_session=True,
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               umask=0o077)
    try:
        for _ in range(32):
            if process.poll() is not None:
                raise Problem("The Chondria helper exited at startup.")
            try:
                talk()
                return
            except (FileNotFoundError, ConnectionRefusedError):
                time.sleep(.15)
        raise Problem("The Chondria helper did not start.")
    except (OSError, Problem):
        process.terminate()
        raise


def tunnel_devices():
    return sorted(device.name for device in Path("/sys/class/net").iterdir()
                  if (device / "tun_flags").is_file() and (device / "operstate").read_text().strip() != "down")


def route_device():
    result = subprocess.run(["ip", "-4", "route", "get", "1.1.1.1"], env=ENV, capture_output=True,
                            text=True, timeout=3, check=True)
    match = re.search(r"(?:^|\s)dev\s+(\S+)", result.stdout)
    return match[1] if match else ""


def diagnose():
    state = safe_status()
    if not state["on"]:
        return state["detail"] if state["label"] != "Disconnected" else "Chondria is disconnected."
    devices = tunnel_devices()
    if not devices:
        return "The helper is on, but Linux has no active tunnel interface."
    if route_device() not in devices:
        return "Tunnel interface found. The default IPv4 test route still uses another interface."
    with urlopen("https://1.1.1.1/cdn-cgi/trace", timeout=8) as response:
        data = response.read(8192)
    if not re.search(rb"(?m)^ip=\S+$", data):
        return "Tunnel route exists, but the HTTPS probe returned an unexpected response."
    return "IPv4 tunnel route verified. HTTPS probe passed."


def change(enabled):
    with transaction():
        if not enabled:
            try:
                talk(False)
            except (FileNotFoundError, ConnectionRefusedError):
                pass
            return
        try:
            code = PROFILE.read_text().strip()
        except FileNotFoundError:
            raise Problem("Add a license before starting treatment.") from None
        if not LICENSE.fullmatch(code):
            raise Problem("The saved license is invalid.")
        start_helper()
        talk(True, code)


def quick(action):
    state = safe_status()
    message = state["detail"]
    if action != "status":
        atomic(QUICK, f"{state['label']}\nWorking…\nPlease wait\n")
        try:
            if action == "toggle":
                if state["label"] == "Status unavailable":
                    raise Problem("The helper did not report its state.")
                change(not state["on"])
                state = safe_status()
                message = state["detail"]
            else:
                message = diagnose()
        except Problem as error:
            message = str(error)
        except (OSError, subprocess.SubprocessError):
            message = "The network probe did not respond."
    button = "Disconnect" if state["on"] else "Connect"
    atomic(QUICK, "\n".join((state["label"], button, message)) + "\n")


def main(action):
    try:
        if action == "provision":
            provision(sys.stdin)
            print("License saved.")
        elif action == "status":
            print(json.dumps(safe_status()))
        elif action == "check":
            print(diagnose())
        elif action in ("connect", "disconnect"):
            change(action == "connect")
            print(json.dumps(safe_status()))
        elif action in ("quick-status", "quick-toggle", "quick-check"):
            quick(action.removeprefix("quick-"))
        else:
            print("Use status, connect, disconnect, check or provision.", file=sys.stderr)
            return 2
    except Problem as error:
        print(error, file=sys.stderr)
        return 1
    except (OSError, subprocess.SubprocessError):
        print("The helper or network did not respond.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) == 2 else "status"))
