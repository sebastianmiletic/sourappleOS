"""Provision the school profile from the native Wi-Fi settings process."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

CONFIG = Path("/opt/muos/config/network/detnsw.eap")
CERT = Path("/mnt/mmc/MUOS/theme/sourapple/explorer/detnsw-ca.pem")
PROFILE = Path("/mnt/mmc/MUOS/network/detnsw.ini")
SERVICE = "/opt/muos/script/init/async/S02network.sh"
DEFAULT_PROFILE = "[network]\nssid=detnsw\ntype=dhcp\nautoconnect=1\npriority=5\n"


def atomic_write(path, contents):
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as file:
        file.write(contents)
        candidate = Path(file.name)
    candidate.replace(path)


def main():
    if sys.argv[1:] == ["--connect-saved"]:
        if not CONFIG.is_file() or not PROFILE.is_file() or not CERT.is_file():
            return 1
        return subprocess.run([SERVICE, "connect", "detnsw"], check=False).returncode
    username = sys.stdin.readline(1025).rstrip("\n")
    password = sys.stdin.readline(1025).rstrip("\n")
    identity = username.strip()
    if not identity or not password or not CERT.is_file():
        return 1
    if "@" not in identity:
        identity += "@detnsw"
    save_only = sys.argv[1:] == ["--save-only"]
    # wpa_supplicant string fields accept raw bytes in hexadecimal. The private
    # file stays on the Linux partition and is never copied to the public profile.
    fields = {
        "ssid": '"detnsw"',
        "scan_ssid": "1",
        "key_mgmt": "WPA-EAP",
        "eap": "PEAP",
        "identity": identity.encode().hex(),
        "password": password.encode().hex(),
        "phase2": '"auth=MSCHAPV2"',
        "ca_cert": f'"{CERT}"',
        "domain_suffix_match": '"detnsw.win"',
        "priority": "5",
    }
    previous = {path: path.read_text() if path.exists() else None for path in (CONFIG, PROFILE)}
    stanza = "network={\n" + "".join(f"\t{key}={value}\n" for key, value in fields.items()) + "}\n"
    PROFILE.parent.mkdir(parents=True, exist_ok=True)
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    atomic_write(CONFIG, stanza)
    try:
        atomic_write(PROFILE, previous[PROFILE] or DEFAULT_PROFILE)
        if save_only:
            return 0
        result = subprocess.run([SERVICE, "connect", "detnsw"], check=False)
        if result.returncode == 0:
            return 0
    except OSError:
        pass
    for path, original in previous.items():
        if original is None:
            path.unlink(missing_ok=True)
        else:
            atomic_write(path, original)
    return 1


if __name__ == "__main__":
    os.umask(0o077)
    sys.exit(main())
