"""Read firmware diagnostics through the DevKit's CP2102 bridge."""

import base64
import binascii
from contextlib import contextmanager
import ctypes as c
from dataclasses import dataclass, replace
import json
from pathlib import Path
import re
from threading import Event, Lock, Thread
import time
import zlib


USB = Path("/sys/bus/usb/devices")
BAUD_RATES = (115200, 57600, 9600)
FIELDS = ("Firmware", "Version", "Hardware", "ESP-IDF", "SD Card")
MAC = re.compile(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}", re.I)
ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
MAX_REPLY = 4096
SCAN_COMMANDS = {"wifi": b"sniffbeacon\n", "ble": b"sniffbt\n", "ibeacon": b"sniffbt -t ibeacon\n",
                 "probe": b"sniffprobe\n"}
INVENTORIES = {"list -a": "wifi", "list -b": "ble"}
MACHINE_PREFIX = b"@MARAUDER:"
AP = re.compile(r"(-\d+)\s+Ch:\s*(\d+)\s+([\da-f:]+)\s+ESSID:\s*(.*)", re.I)
CACHED_AP = re.compile(r"\[(\d+)\]\[CH:(\d+)\] (.*) (-\d+)(?: \(selected\))?")
CACHED_BLE = re.compile(r"\[(\d+)\]\[RSSI:(-?\d+)\]\s*(.*)")
BLE = re.compile(r"(-\d+)\s+Device:\s*(.*)")
PROBE = re.compile(r"-\d+\s+Ch:\s*(\d+)\s+Client:\s*[\da-f:]+\s+Requesting:", re.I)
AP_INFO = re.compile(r"info -a (0|[1-9][0-9]{0,3})\Z")
SCAN_SECONDS = 12
CHANNEL_CHOICES = tuple(range(1, 12))
CHANNEL_COMMANDS = frozenset(f"channel -s {channel}" for channel in CHANNEL_CHOICES)
PROTOCOL_COMMAND = "protocolinfo --machine <transaction-id>"
BACKUP_STATUS_COMMAND = "backupstatus --machine <transaction-id>"
SSID_INVENTORY = "list -s"
JOIN_SAVED_WIFI = "join -s"
# Firmware tries at most five stored profiles, up to ten seconds per join.
JOIN_SAVED_TIMEOUT = 65
MACHINE_INPUT = re.compile(r"(protocolinfo|backupstatus) --machine ([A-Za-z0-9_.-]{1,40})\Z")
SD_TEXT_COMMAND = re.compile(r"sdstream /diagnostics/[A-Za-z0-9][A-Za-z0-9_-]{0,63}\.(?:txt|csv|json)\Z")
SD_MAX_BYTES = 32768
PROMPT = re.compile(rb"(?:^|[\r\n])>[ \t]*\Z")
READ_COMMANDS = {
    "info": "Read firmware and board details",
    PROTOCOL_COMMAND: "Verify the serial protocol",
    "channel": "Read the firmware's current Wi-Fi channel",
    "list -a": "Read the firmware's access point inventory",
    "list -b": "Read the firmware's BLE inventory",
    SSID_INVENTORY: "Read the firmware's SSID inventory",
    "backupstatus": "Read the SPIFFS backup status",
    BACKUP_STATUS_COMMAND: "Read SPIFFS backup status with a transaction ID",
    "ls /": "List the top level of the SD card",
    "recon status": "Read the firmware's native Recon state",
    "settings": "Read the firmware's settings",
    "help": "Read the firmware's diagnostic help entries",
}
COMMANDS = {
    **READ_COMMANDS,
    "sniffbeacon": "Start a bounded Wi-Fi access point scan",
    "sniffbt": "Start a bounded BLE discovery scan",
    "sniffbt -t ibeacon": "Observe advertisements identified as iBeacon by the firmware",
    "sniffprobe": "Count probe requests by channel without retaining addresses or names",
    "stopscan": "Stop the active scan and wait for its reply",
    "reboot": "Restart the ESP32 from the Reboot tile",
}


class UsbError(OSError):
    pass


def diagnostic_command(command):
    return (command in COMMANDS or command in CHANNEL_COMMANDS or MACHINE_INPUT.fullmatch(command) is not None
            or SD_TEXT_COMMAND.fullmatch(command) is not None or AP_INFO.fullmatch(command) is not None)


def bridges():
    candidates = []
    for path in USB.glob("*-*"):
        try:
            if ((path / "idVendor").read_text().strip() == "10c4"
                    and (path / "idProduct").read_text().strip() == "ea60"
                    and (path / "authorized").read_text().strip() == "1"):
                candidates.append(tuple(int((path / name).read_text()) for name in ("busnum", "devnum")))
        except OSError:
            continue
    return tuple(sorted(candidates))


@contextmanager
def bridge(baud):
    """Claim the one CP2102 using the interface observed on the DevKit V1."""
    usb = c.CDLL("libusb-1.0.so.0")
    p, i, u, u8, u16 = c.c_void_p, c.c_int, c.c_uint, c.c_uint8, c.c_uint16
    signatures = {
        "init": (i, c.POINTER(p)), "exit": (None, p),
        "open_device_with_vid_pid": (p, p, u16, u16), "close": (None, p),
        "get_device": (p, p), "get_bus_number": (u8, p), "get_device_address": (u8, p),
        "claim_interface": (i, p, i), "release_interface": (i, p, i),
        "control_transfer": (i, p, u8, u8, u16, u16, p, u16, u),
        "bulk_transfer": (i, p, u8, p, i, c.POINTER(i), u),
    }
    for name, (ret, *args) in signatures.items():
        function = getattr(usb, "libusb_" + name)
        function.restype, function.argtypes = ret, args

    ctx = p()
    if usb.libusb_init(c.byref(ctx)):
        raise UsbError("Could not initialize USB")
    try:
        ports = bridges()
        if len(ports) != 1:
            raise UsbError("Connect exactly one CP2102 bridge")
        address = ports[0]
        handle = usb.libusb_open_device_with_vid_pid(ctx, 0x10C4, 0xEA60)
        if not handle:
            raise UsbError("Could not open the CP2102")
        try:
            found = usb.libusb_get_device(handle)
            if (usb.libusb_get_bus_number(found), usb.libusb_get_device_address(found)) != address:
                raise UsbError("The selected CP2102 changed")
            status = usb.libusb_claim_interface(handle, 0)
            if status:
                raise UsbError(f"CP2102 interface unavailable ({status})")
            try:
                # Silicon Labs AN571: IFC_ENABLE, SET_BAUDRATE and SET_LINE_CTL (8N1).
                def configure(request, value=0, data=b""):
                    result = usb.libusb_control_transfer(handle, 0x41, request, value, 0, data or None, len(data), 400)
                    if result != len(data):
                        raise UsbError(f"CP2102 UART setup failed ({result})")

                configure(0x00, 1)
                configure(0x1E, data=baud.to_bytes(4, "little"))
                configure(0x03, 0x0800)
                yield usb, handle
            finally:
                usb.libusb_control_transfer(handle, 0x41, 0x00, 0, 0, None, 0, 150)
                usb.libusb_release_interface(handle, 0)
        finally:
            usb.libusb_close(handle)
    finally:
        usb.libusb_exit(ctx)


@contextmanager
def serial_link(baud):
    with bridge(baud) as (usb, handle):
        size = c.c_int()
        packet = c.create_string_buffer(512)

        def read(timeout):
            size.value = 0
            code = usb.libusb_bulk_transfer(handle, 0x81, packet, len(packet), c.byref(size), timeout)
            if code not in (0, -7):
                raise UsbError(f"USB read failed ({code})")
            return packet.raw[:size.value]

        def send(request):
            code = usb.libusb_bulk_transfer(handle, 0x01, request, len(request), c.byref(size), 400)
            if code or size.value != len(request):
                raise UsbError(f"USB write did not complete ({code})")

        for _ in range(4):
            if not read(50):
                break
        yield send, read


def identify(baud, stop):
    with serial_link(baud) as (send, read):
        if stop.is_set():
            raise UsbError("Request cancelled")
        tx = str(time.monotonic_ns() % 100000000).encode()
        send(b"protocolinfo --machine " + tx + b"\n")
        protocol_reply = bytearray()
        deadline = time.monotonic() + .9
        protocol = None
        while not stop.is_set() and time.monotonic() < deadline and len(protocol_reply) < MAX_REPLY:
            protocol_reply.extend(read(100))
            protocol = machine_info(protocol_reply, tx)
            if protocol:
                break
        if stop.is_set():
            raise UsbError("Request cancelled")
        send(b"info\n")
        reply = bytearray()
        deadline = time.monotonic() + 2
        while not stop.is_set() and time.monotonic() < deadline and len(reply) < MAX_REPLY:
            reply.extend(read(120))
            if b"Version:" in reply and reply.rstrip().endswith(b">"):
                break
        text = MAC.sub("[address hidden]", ANSI.sub("", reply[:MAX_REPLY].decode("ascii", "replace")))
        lines = tuple("".join(ch for ch in line if ch.isprintable())[:120] for line in text.splitlines())
        fields = tuple((key, value.strip()) for line in lines
                       for key, _, value in (line.partition(":"),) if key in FIELDS and value.strip())
        if not any(key == "Version" for key, _ in fields):
            raise UsbError("No firmware identification received")
        if protocol:
            fields += (("Serial protocol", "Marauder v1"),)
        return fields, lines


def machine_reply(reply, command, transaction):
    for raw in reply.splitlines():
        line = raw.lstrip(b"> ")
        if not line.startswith(MACHINE_PREFIX):
            continue
        try:
            message = json.loads(line[len(MACHINE_PREFIX):])
        except (ValueError, UnicodeError):
            continue
        if (isinstance(message, dict) and message.get("tx") == transaction.decode("ascii")
                and message.get("command") == command and message.get("status") in ("success", "error")):
            return message, line.decode("utf-8", "replace")
    return None


def machine_info(reply, transaction):
    frame = machine_reply(reply, "protocolinfo", transaction)
    if frame and frame[0].get("protocol") == 1 and frame[0]["status"] == "success":
        return frame[0]
    return None


def display_machine(command, message, raw):
    if message.get("protocol") != 1:
        return (f"Unsupported protocol version: {message.get('protocol')}", raw)
    if message["status"] == "error":
        return (f"Firmware error: {message.get('code') or 'Unknown error'}", raw)
    if command == "backupstatus":
        counts = (message.get("files"), message.get("bytes"))
        if not all(type(value) is int and value >= 0 for value in counts):
            return ("Firmware returned invalid backup counts", raw)
        return (f"Backup status: {counts[0]} files, {counts[1]} bytes", raw)
    capabilities = message.get("capabilities")
    if not isinstance(capabilities, list):
        return ("Marauder protocol 1 · capabilities unavailable", raw)
    return ("Marauder protocol 1 · transaction matched",
            f"Firmware: {message.get('firmware') or 'Unavailable'}",
            *(f"Capability: {item}" for item in capabilities if isinstance(item, str)), raw)


def serial_text(raw):
    text = ANSI.sub("", raw.decode("utf-8", "replace"))
    return "".join(char for char in text if char.isprintable() or char == "\t")


def stream_sd_text(command, baud, stop):
    if not SD_TEXT_COMMAND.fullmatch(command):
        raise UsbError("Choose a .txt, .csv, or .json file under /diagnostics/")
    content = bytearray()
    pending = bytearray()
    expected = None
    deadline = time.monotonic() + 12
    with serial_link(baud) as (send, read):
        if stop.is_set():
            raise UsbError("Request cancelled")
        send(command.encode("ascii") + b"\n")
        while not stop.is_set() and time.monotonic() < deadline:
            pending.extend(read(120))
            while (end := pending.find(b"\n")) != -1:
                line = bytes(pending[:end]).strip().lstrip(b"> ")
                del pending[:end + 1]
                if line.startswith(b"@MARAUDER:DATA:"):
                    if expected is None:
                        raise UsbError("SD data arrived before its header")
                    try:
                        content.extend(base64.b64decode(line[len(b"@MARAUDER:DATA:"):], validate=True))
                    except binascii.Error:
                        raise UsbError("Invalid base64 in SD response") from None
                    if len(content) > expected:
                        raise UsbError("SD response exceeded the expected length")
                elif line.startswith(MACHINE_PREFIX):
                    try:
                        frame = json.loads(line[len(MACHINE_PREFIX):])
                    except (ValueError, UnicodeError):
                        raise UsbError("Invalid SD response frame") from None
                    if not isinstance(frame, dict) or frame.get("command") != "sdstream":
                        continue
                    if frame.get("protocol") != 1:
                        return ("Unsupported SD stream protocol", serial_text(line))
                    status = frame.get("status")
                    if status == "error":
                        code = frame.get("code") or "Unknown error"
                        hint = ("Stop the firmware operation with stopscan, then try again.",) if code == "BUSY" else ()
                        return (f"Firmware error: {code}", serial_text(line), *hint)
                    if status == "begin":
                        size = frame.get("bytes")
                        if expected is not None or type(size) is not int or not 0 <= size <= SD_MAX_BYTES:
                            raise UsbError("SD stream exceeds preview limits or has an invalid header")
                        if frame.get("encoding") != "base64":
                            raise UsbError("Unsupported SD stream encoding")
                        expected = size
                    elif status == "success":
                        checksum = f"{zlib.crc32(content):08x}"
                        if expected is None or frame.get("bytes") != expected or len(content) != expected:
                            raise UsbError("SD stream byte count did not match")
                        if frame.get("crc32") != checksum:
                            raise UsbError("SD stream CRC did not match")
                        return (f"SD text verified · {expected} bytes", serial_text(line),
                                *(serial_text(row) for row in content.splitlines()))
            if len(pending) > MAX_REPLY:
                raise UsbError("SD response contained an oversized line")
    raise UsbError("Request cancelled" if stop.is_set() else "Timed out waiting for the SD stream")


def console_read(command, baud, stop):
    if SD_TEXT_COMMAND.fullmatch(command):
        return stream_sd_text(command, baud, stop)
    machine_input = MACHINE_INPUT.fullmatch(command)
    ap_info = AP_INFO.fullmatch(command)
    if (command not in READ_COMMANDS and command not in CHANNEL_COMMANDS
            and machine_input is None and command not in ("stopscan", JOIN_SAVED_WIFI) and ap_info is None):
        raise UsbError("Command unavailable in Icarus")
    machine = command in (PROTOCOL_COMMAND, BACKUP_STATUS_COMMAND) or machine_input is not None
    verb = command.split()[0]
    transaction = (machine_input[2] if machine_input else str(time.monotonic_ns() % 100000000)).encode()
    wire = verb.encode("ascii") + b" --machine " + transaction if machine else command.encode("ascii")
    with serial_link(baud) as (send, read):
        if stop.is_set():
            raise UsbError("Request cancelled")
        if ap_info and not any(row.index == int(ap_info[1]) for row in cached_inventory("wifi", send, read, stop)):
            raise UsbError("AP index is no longer in the firmware inventory. Refresh the list.")
        send(wire + b"\n")
        buffer = bytearray()
        timeout = {"help": 4, JOIN_SAVED_WIFI: JOIN_SAVED_TIMEOUT}.get(command, 2.2)
        deadline = time.monotonic() + timeout
        limit = 32768 if command == "help" else MAX_REPLY
        while not stop.is_set() and time.monotonic() < deadline and len(buffer) < limit:
            buffer.extend(read(100))
            if machine:
                frame = machine_reply(buffer, verb, transaction)
                if frame:
                    return display_machine(verb, *frame)
            elif PROMPT.search(buffer):
                raw = buffer.splitlines()
                reply = tuple(clean_line(line) for line in raw)
                echo = "#" + command
                if echo in reply:
                    output = reply[reply.index(echo) + 1:]
                    if command == "help":
                        advertised = {line.split(maxsplit=1)[0] for line in output if line}
                        if not {"sniffbeacon", "sniffbt", "list"}.issubset(advertised):
                            continue
                        safe_syntax = {"channel", "protocolinfo", "backupstatus", "sniffbeacon"}
                        syntax = tuple(line for line in output if line and line.split(maxsplit=1)[0] in safe_syntax)
                        forms = tuple(f"{name} · {note}" for name, note in COMMANDS.items()
                                      if name.split()[0] in advertised and name.split()[0] not in
                                      {line.split(maxsplit=1)[0] for line in syntax})
                        return (*syntax, *forms) or ("No diagnostic entries advertised",)
                    if command == "settings":
                        return tuple(MAC.sub("[address hidden]", line)[:110] for line in output
                                     if line and not re.search(r"pass(word|phrase)?|secret|token|credential",
                                                               line, re.I)) or ("No rows returned",)
                    lines = tuple(serial_text(line) for line in raw[reply.index(echo) + 1:-1])
                    if ap_info:
                        lines = tuple(line for line in lines if not line.lstrip().startswith("Complete EAPOL:"))
                    return lines or ("No rows returned",)
    raise UsbError("Request cancelled" if stop.is_set() else "Timed out waiting for the firmware reply")


def saved_wifi_status(lines):
    for line in lines:
        if line.startswith("Connected to saved WiFi: "):
            return "Connected to saved Wi-Fi"
        if line.strip() == "There are no saved WiFi credentials":
            return "ESP32 has no saved Wi-Fi profiles"
        if line.strip() == "Could not connect to any saved WiFi network":
            return "ESP32 could not connect to a saved Wi-Fi network"
    return "Firmware did not confirm a Wi-Fi connection"


def ssid_inventory_status(lines):
    output = tuple(line.strip() for line in lines if line.strip())
    if not output or not re.fullmatch(r"\d+ selected", output[-1]):
        return "Unexpected SSID inventory reply"
    rows = output[:-1]
    if any(not re.match(r"^\[\d+\]", row) for row in rows):
        return "Unexpected SSID inventory reply"
    return f"{len(rows)} SSID entries" if rows else "ESP32 SSID inventory is empty"

@dataclass(frozen=True)
class Observation:
    name: str
    rssi: int
    channel: int | None = None
    address: str = ""
    index: int | None = None


def clean_line(line):
    text = ANSI.sub("", line.decode("utf-8", "replace")).lstrip("> ").strip()
    return "".join(ch for ch in text if ch.isprintable())


def parse_observation(mode, line):
    text = clean_line(line)
    matcher = AP if mode == "wifi" else BLE
    record = matcher.fullmatch(text)
    if not record:
        return None
    if mode == "wifi":
        rssi, channel, address, name = record.groups()
        if not 1 <= int(channel) <= 14 or not re.fullmatch(r"(?:[\da-f]{1,2}:){5}[\da-f]{1,2}", address, re.I):
            return None
        return Observation(name[:48] or "Hidden network", int(rssi), int(channel), address.lower())
    rssi, name = record.groups()
    return bluetooth_observation(rssi, name)


def bluetooth_observation(rssi, name):
    address = name.lower() if MAC.fullmatch(name) else ""
    return Observation("Unnamed BLE device" if address else (name[:48] or "Unnamed BLE device"), int(rssi), address=address)


def inventory_rows(mode, lines):
    matcher = CACHED_AP if mode == "wifi" else CACHED_BLE
    seen = []
    for line in lines:
        match = matcher.fullmatch(line.strip())
        if not match:
            continue
        if mode == "wifi":
            index, channel, name, rssi = match.groups()
            if 1 <= int(channel) <= 14:
                seen.append(Observation(name[:48] or "Hidden network", int(rssi), int(channel), index=int(index)))
        else:
            index, rssi, name = match.groups()
            seen.append(replace(bluetooth_observation(rssi, name), index=int(index)))
    return tuple(sorted(seen, key=lambda item: -item.rssi)[:64])


def cached_inventory(mode, send, read, cancelled):
    command = b"list -a" if mode == "wifi" else b"list -b"
    send(command + b"\n")
    reply = bytearray()
    deadline = time.monotonic() + 1.2
    while not cancelled.is_set() and time.monotonic() < deadline and len(reply) < MAX_REPLY:
        reply.extend(read(100))
        if PROMPT.search(reply):
            lines = [clean_line(line) for line in reply.splitlines()]
            if (echo := "#" + command.decode()) in lines:
                return inventory_rows(mode, lines[lines.index(echo) + 1:])
    if cancelled.is_set():
        return ()
    raise UsbError("Firmware inventory did not answer")


def stop_radio(send, read, trace):
    send(b"stopscan\n")
    stopped = b""
    timeout = time.monotonic() + 1
    while time.monotonic() < timeout:
        stopped = (stopped + read(100))[-1024:]
        if b"Stopping WiFi tran/recv" in stopped:
            trace("Stopping WiFi tran/recv")
            return
    raise UsbError("ESP32 did not acknowledge scan stop")


def scan_notice(raw, trace):
    line = clean_line(raw)
    if line.startswith("Starting") and line.endswith(". Stop with stopscan"):
        trace(line)
    elif line in ("Bluetooth not supported", "WiFi not supported", "Wi-Fi not supported"):
        raise UsbError(line)


def scan(mode, baud, cancelled, publish, trace=lambda line: None, *, continuous=False):
    seen = {}
    result_mode = "ble" if mode == "ibeacon" else mode
    confirmed = mode != "ibeacon"
    with serial_link(baud) as (send, read):
        pending = b""
        sent = False
        try:
            if cancelled.is_set():
                return False
            if mode == "ibeacon":
                # The firmware's info view can leave the radio state marked busy.
                stop_radio(send, read, trace)
            send(SCAN_COMMANDS[mode])
            sent = True
            deadline = float("inf") if continuous else time.monotonic() + SCAN_SECONDS
            next_update = 0
            while not cancelled.is_set() and time.monotonic() < deadline:
                parts = re.split(rb"[\r\n]+", pending + read(120))
                pending = parts.pop()[-512:]
                for line in parts:
                    scan_notice(line, trace)
                    if mode == "ibeacon" and clean_line(line) == "StartingiBeacon sniff. Stop with stopscan":
                        confirmed = True
                    if not confirmed:
                        continue
                    record = parse_observation(result_mode, line[:512])
                    if record:
                        trace(serial_text(line[:512]))
                        key = record.address or record.name
                        if key in seen or len(seen) < 64:
                            seen[key] = record
                if time.monotonic() >= next_update:
                    publish(tuple(sorted(seen.values(), key=lambda item: -item.rssi)))
                    next_update = time.monotonic() + .25
        finally:
            if sent:
                stop_radio(send, read, trace)
        if not confirmed and not cancelled.is_set():
            raise UsbError("ESP32 did not confirm iBeacon mode")
        if (result_mode == "ble" or not seen) and not cancelled.is_set():
            cached = cached_inventory(result_mode, send, read, cancelled)
            if cached:
                publish(cached)
                return True
    publish(tuple(sorted(seen.values(), key=lambda item: -item.rssi)))
    return False


def observe_probes(baud, cancelled, publish, trace, *, continuous=False):
    counts = {}
    with serial_link(baud) as (send, read):
        if cancelled.is_set():
            return
        send(SCAN_COMMANDS["probe"])
        deadline = float("inf") if continuous else time.monotonic() + SCAN_SECONDS
        pending = b""
        try:
            while not cancelled.is_set() and time.monotonic() < deadline:
                lines = re.split(rb"[\r\n]+", pending + read(120))
                pending = lines.pop()[-512:]
                for raw in lines:
                    scan_notice(raw, trace)
                    match = PROBE.match(clean_line(raw))
                    if match and 1 <= (channel := int(match[1])) <= 14:
                        counts[channel] = counts.get(channel, 0) + 1
                publish(tuple(sorted(counts.items())))
        finally:
            stop_radio(send, read, trace)


@dataclass(frozen=True)
class ScanResult:
    status: str = ""
    observations: tuple = ()


@dataclass(frozen=True)
class DiagnosticState:
    status: str = "Looking for the CP2102…"
    fields: tuple = ()
    lines: tuple = ()
    active_scan: str = ""
    wifi: ScanResult = ScanResult()
    ble: ScanResult = ScanResult()
    activity: tuple = ()
    console: tuple = ()
    console_status: str = ""
    ssid_reply: tuple = ()
    ssid_status: str = ""
    recon_status: str = ""
    probe_counts: tuple = ()
    probe_status: str = ""

    def result(self, mode):
        return self.wifi if mode == "wifi" else self.ble


class Diagnostics:
    def __init__(self):
        self.state = DiagnosticState()
        self.baud = BAUD_RATES[0]
        self.stop, self.wake = Event(), Event()
        self.lock = Lock()
        self.pending = ""
        self.active = False
        self.continuous = False
        self.cancel_scan = Event()
        self.worker = Thread(target=self.run, daemon=True, name="icarus-usb")
        self.worker.start()

    def refresh(self, step=0):
        with self.lock:
            if self.active or self.pending:
                return
            self.baud = BAUD_RATES[(BAUD_RATES.index(self.baud) + step) % len(BAUD_RATES)]
            self.pending = "info"
        self.wake.set()

    def stop_scan(self):
        with self.lock:
            if self.pending in SCAN_COMMANDS or self.pending == "recon":
                self.pending = ""
            self.cancel_scan.set()

    def start_recon(self):
        with self.lock:
            if self.active or self.pending:
                return "Wait for the current request to finish"
            fields = dict(self.state.fields)
            if fields.get("Version") != "v1.21.1" or fields.get("SD Card") != "Not Connected":
                return "Recon needs a verified ESP32 with no SD card"
            self.cancel_scan.clear()
            self.pending = "recon"
        self.wake.set()
        return ""

    def reboot(self):
        with self.lock:
            if self.active or self.pending:
                return "Wait for the current request to finish"
            if dict(self.state.fields).get("Version") != "v1.21.1":
                return "Connect a verified Marauder v1.21.1 device"
            self.pending = "reboot"
        self.wake.set()
        return ""

    def execute(self, command, *, saved_wifi_confirmed=False, continuous=False):
        if command == "stopscan":
            with self.lock:
                if self.pending in SCAN_COMMANDS or self.pending == "recon":
                    self.pending = ""
                    self.cancel_scan.set()
                    self.update(console_status="Scan cancelled before starting")
                    return ""
                if self.state.active_scan:
                    self.cancel_scan.set()
                    self.update(console_status="Stopping discovery…")
                    return ""
        if command == JOIN_SAVED_WIFI:
            if not saved_wifi_confirmed:
                return "Confirm saved Wi-Fi from the join menu"
        elif not diagnostic_command(command):
            return "Command unavailable in Icarus"
        if command == "reboot":
            return "Open the Reboot tile to confirm"
        with self.lock:
            if self.active or self.pending:
                return "Wait for the current request to finish"
            if dict(self.state.fields).get("Version") != "v1.21.1":
                return "Connect a verified Marauder v1.21.1 device"
            mode = next((mode for mode, wire in SCAN_COMMANDS.items() if wire == (command + "\n").encode()), None)
            if mode:
                if dict(self.state.fields).get("SD Card") != "Not Connected":
                    return "Discovery requires a device with no capture card"
                self.cancel_scan.clear()
                self.pending = mode
                self.continuous = continuous and mode in ("wifi", "probe")
                if mode == "probe":
                    self.update(probe_counts=(), probe_status="Waiting for ESP32…")
            else:
                self.pending = ("console", command)
                if command == SSID_INVENTORY:
                    self.update(ssid_reply=(), ssid_status="Reading ESP32 SSID inventory…")
                if command == JOIN_SAVED_WIFI:
                    self.update(console_status="Waiting for the ESP32 to connect…")
        self.wake.set()
        return ""

    def update(self, message="", **changes):
        if message:
            changes["activity"] = (*self.state.activity, message)[-24:]
        self.state = replace(self.state, **changes)

    def run_discovery(self, mode, baud, combined=False, continuous=False):
        label = {"wifi": "Wi-Fi", "ble": "Bluetooth", "ibeacon": "iBeacon"}[mode]
        result_mode = "ble" if mode == "ibeacon" else mode

        def publish(records):
            if self.state.result(result_mode).observations != records:
                self.update(**{result_mode: ScanResult(f"{label} scanning…", records)})

        self.update(f"{label} inventory started", active_scan=mode, console_status=f"{label} discovery running…",
                    console=(*self.state.console, "$ " + SCAN_COMMANDS[mode].decode().strip())[-48:],
                    **{result_mode: ScanResult(f"{label} scanning…")})
        if combined:
            self.update(recon_status=f"Recon · {label} discovery")
        complete = False
        trace = []

        def record(line):
            trace.append(line)
            if len(trace) > 32:
                del trace[0]

        try:
            cached = scan(mode, baud, self.cancel_scan, publish, record, **({"continuous": True} if continuous else {}))
            if not self.state.result(result_mode).observations and not self.cancel_scan.wait(.35):
                self.update(**{result_mode: ScanResult(f"{label} scanning again…")})
                cached = scan(mode, baud, self.cancel_scan, publish, record)
            records = self.state.result(result_mode).observations
            status = f"{len(records)} found" if records else "No observations this scan"
            if cached:
                status = f"{len(records)} in device cache"
            if self.cancel_scan.is_set():
                status = f"Stopped · {status}"
            if mode == "ibeacon":
                status = f"iBeacon · {status}"
            complete = True
        except OSError as error:
            status = str(error)
        summary = status if status.startswith(f"{label} · ") else f"{label} · {status}"
        self.update(summary, console_status=summary,
                    console=(*self.state.console, *trace, summary)[-160:],
                    **{result_mode: replace(self.state.result(result_mode), status=status)})
        return complete

    def run_probe_observation(self, baud, continuous=False):
        self.update(active_scan="probe", probe_counts=(), probe_status="Counting probe requests…",
                    console_status="Counting probe requests…", console=(*self.state.console, "$ sniffprobe")[-160:])

        def publish(counts):
            if counts != self.state.probe_counts:
                self.update(probe_counts=counts)

        trace = []
        try:
            def record(line):
                trace.append(line)
                if len(trace) > 32:
                    del trace[0]
            observe_probes(baud, self.cancel_scan, publish, record, continuous=continuous)
            total = sum(count for _, count in self.state.probe_counts)
            status = f"{total} probe reports"
            if self.cancel_scan.is_set():
                status = f"Stopped · {status}"
        except OSError as error:
            status = str(error)
        self.update(probe_status=status, console_status=status,
                    console=(*self.state.console, *trace, status)[-160:])

    def restart_board(self, baud):
        self.update(status="Restarting ESP32…", fields=(), lines=(), wifi=ScanResult(), ble=ScanResult(), recon_status="",
                    probe_counts=(), probe_status="", ssid_reply=(), ssid_status="")
        try:
            with serial_link(baud) as (send, _read):
                send(b"reboot\n")
            error = "Firmware did not return after reboot"
            for _ in range(3):
                if self.stop.wait(1.1):
                    return
                try:
                    fields, lines = identify(baud, self.stop)
                    self.update("Reboot sent and firmware identified again", status="Connected · CP2102",
                                fields=fields, lines=lines)
                    return
                except OSError:
                    continue
        except OSError as exc:
            error = str(exc)
        self.update(error, status=error)

    def run(self):
        previous = None
        while not self.stop.is_set():
            ports = bridges()
            with self.lock:
                request = (self.pending or ("info" if ports != previous else "")) if len(ports) == 1 else ""
                if len(ports) == 1 and ports != previous and request != "info":
                    request = "info"
                self.pending = ""
                self.active = bool(request)
                baud = self.baud
            if request in SCAN_COMMANDS or request == "recon":
                if request == "recon":
                    self.update(wifi=ScanResult(), ble=ScanResult())
                    complete = self.run_discovery("wifi", baud, combined=True)
                    if complete and not self.cancel_scan.is_set():
                        complete = self.run_discovery("ble", baud, combined=True)
                    status = "Recon stopped" if self.cancel_scan.is_set() else "Recon complete" if complete else "Recon interrupted"
                    self.update(status, recon_status=status)
                elif request == "probe":
                    self.run_probe_observation(baud, continuous=getattr(self, "continuous", False))
                else:
                    self.run_discovery(request, baud, **({"continuous": True} if getattr(self, "continuous", False) else {}))
                with self.lock:
                    self.update(active_scan="")
                    self.active = False
            elif request == "reboot":
                self.restart_board(baud)
                with self.lock:
                    self.active = False
            elif isinstance(request, tuple):
                _, command = request
                radio = INVENTORIES.get(command)
                waiting = "Waiting for the ESP32 to connect…" if command == JOIN_SAVED_WIFI else "Waiting for firmware…"
                self.update(console_status=waiting,
                            console=(*self.state.console, "$ " + command)[-48:])
                if radio:
                    self.update(**{radio: replace(self.state.result(radio), status="Reading firmware inventory…")})
                try:
                    lines = console_read(command, baud, self.stop)
                    status = lines[0] if lines[0].startswith(("Firmware error:", "Unsupported")) else "Firmware replied"
                    if command == JOIN_SAVED_WIFI:
                        status = saved_wifi_status(lines)
                    if command == SSID_INVENTORY:
                        status = ssid_inventory_status(lines)
                    inventory = inventory_rows(radio, lines) if radio else ()
                    inventory_status = f"{len(inventory)} in device cache"
                except OSError as error:
                    status = str(error)
                    lines = (status,)
                    inventory = self.state.result(radio).observations if radio else ()
                    inventory_status = status
                with self.lock:
                    if radio:
                        self.update(**{radio: ScanResult(inventory_status, inventory)})
                    if command == SSID_INVENTORY:
                        self.update(ssid_reply=lines, ssid_status=status)
                    self.update(console_status=status, console=(*self.state.console, *lines)[-160:])
                    self.active = False
            elif request:
                with self.lock:
                    if ports != previous:
                        self.update(wifi=ScanResult(), ble=ScanResult(), console=(), console_status="", recon_status="",
                                    probe_counts=(), probe_status="", ssid_reply=(), ssid_status="")
                    self.update(status="Reading firmware information…", fields=(), lines=())
                try:
                    fields, lines = identify(baud, self.stop)
                    self.update("USB identification complete", status="Connected · CP2102", fields=fields, lines=lines)
                except OSError as error:
                    self.update(str(error), status=str(error))
                finally:
                    with self.lock:
                        self.active = False
            elif ports != previous:
                status = "ESP32 disconnected" if not ports else "Connect only one CP2102"
                with self.lock:
                    self.update(status, status=status, fields=(), lines=(),
                                wifi=ScanResult(), ble=ScanResult(), console=(), console_status="", recon_status="",
                                probe_counts=(), probe_status="", ssid_reply=(), ssid_status="")
            previous = ports
            self.wake.wait(.65)
            self.wake.clear()

    def close(self):
        self.stop.set()
        self.cancel_scan.set()
        self.wake.set()
        self.worker.join(1.25)
