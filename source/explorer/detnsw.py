"""Join detnsw from the handheld terminal using the school's trust settings."""
import getpass
import json
import re
import socket
import tempfile
import time
from pathlib import Path

SUPPLICANT = "/run/wpa_supplicant/wlan0"


def connect(identity, password, certificate, domain):
    identity = identity.strip()
    certificate = Path(certificate).expanduser().resolve()
    domain = domain.strip().lower()
    if not identity or any(ord(char) < 32 for char in identity):
        raise ValueError("Enter your school username.")
    if not password or any(ord(char) < 32 for char in password):
        raise ValueError("Enter your school password.")
    if not certificate.is_file():
        raise ValueError("The RADIUS CA certificate is missing.")
    if not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", domain):
        raise ValueError("Enter the school’s RADIUS server name.")

    with tempfile.TemporaryDirectory(prefix="sourapple-wifi-", dir="/run") as temporary:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as channel:
            channel.bind(str(Path(temporary) / "ctrl"))
            channel.settimeout(2)
            channel.connect(SUPPLICANT)

            def command(value):
                channel.send(value.encode())
                answer = channel.recv(8192).decode(errors="replace").strip()
                if answer.startswith("FAIL") or answer == "UNKNOWN COMMAND":
                    raise RuntimeError("The Wi-Fi service rejected a connection setting.")
                return answer

            networks = command("LIST_NETWORKS").splitlines()[1:]
            previous = next((line.split("\t", 1)[0] for line in networks if "[CURRENT]" in line), None)
            old = [fields[0] for line in networks if len(fields := line.split("\t")) > 1 and fields[1] == "detnsw"]
            network = command("ADD_NETWORK")
            if not network.isdecimal():
                raise RuntimeError("Could not create a network profile.")
            try:
                fields = {
                    "ssid": '"detnsw"', "key_mgmt": "WPA-EAP", "eap": "PEAP",
                    "phase2": '"auth=MSCHAPV2"', "identity": json.dumps(identity, ensure_ascii=False),
                    "password": json.dumps(password, ensure_ascii=False),
                    "ca_cert": json.dumps(str(certificate), ensure_ascii=False),
                    "domain_match": json.dumps(domain),
                }
                for key, value in fields.items():
                    command(f"SET_NETWORK {network} {key} {value}")
                command(f"SELECT_NETWORK {network}")
                for _ in range(25):
                    status = command("STATUS").splitlines()
                    if "ssid=detnsw" in status and "wpa_state=COMPLETED" in status:
                        break
                    time.sleep(1)
                else:
                    raise RuntimeError("Could not authenticate to detnsw.")
            except (OSError, RuntimeError, KeyboardInterrupt):
                command(f"REMOVE_NETWORK {network}")
                if previous is not None:
                    command(f"SELECT_NETWORK {previous}")
                raise
            for item in old:
                command(f"REMOVE_NETWORK {item}")
            # Restore availability of the other saved networks after SELECT_NETWORK.
            for line in networks:
                item, *info = line.split("\t")
                if item not in old and "[DISABLED]" not in info[-1]:
                    command(f"ENABLE_NETWORK {item}")
            command("SAVE_CONFIG")



if __name__ == "__main__":
    try:
        identity = input("School username or email: ")
        password = getpass.getpass("School password: ")
        certificate = input("School RADIUS CA certificate path: ")
        domain = input("School RADIUS server name: ")
        connect(identity, password, certificate, domain)
        print("Connected to detnsw.")
    except (OSError, RuntimeError, ValueError) as error:
        raise SystemExit(str(error)) from None
