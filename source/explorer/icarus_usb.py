"""Read firmware diagnostics through the DevKit's CP2102 bridge."""

from contextlib import contextmanager
import ctypes as c
from dataclasses import dataclass, replace
import json
from pathlib import Path
import re
from threading import Event, Lock, Thread
import time


USB = Path("/sys/bus/usb/devices")
BAUD_RATES = (115200, 57600, 9600)
FIELDS = ("Firmware", "Version", "Hardware", "ESP-IDF", "SD Card")
MAC = re.compile(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}", re.I)
ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
MAX_REPLY = 4096
SCAN_COMMANDS = {"wifi": b"sniffbeacon\n", "ble": b"sniffbt\n"}
MACHINE_PREFIX = b"@MARAUDER:"
AP = re.compile(r"(-\d+)\s+Ch:\s*(\d+)\s+([\da-f:]+)\s+ESSID:\s*(.*)", re.I)
CACHED_AP = re.compile(r"\[\d+\]\[CH:(\d+)\] (.*) (-\d+)(?: \(selected\))?")
CACHED_BLE = re.compile(r"\[\d+\]\[RSSI:(-?\d+)\]\s*(.*)")
BLE = re.compile(r"(-\d+)\s+Device:\s*(.*)")
SCAN_SECONDS = 12
READ_COMMANDS = {
    "info": "Read firmware and board details",
    "protocolinfo --machine <transaction-id>": "Verify the serial protocol",
    "channel": "Read the firmware's current Wi-Fi channel",
    "list -a": "Read the firmware's access point inventory",
    "list -b": "Read the firmware's BLE inventory",
    "recon status": "Read the firmware's native Recon state",
    "settings": "Read the firmware's settings",
    "help": "Read the firmware's diagnostic help entries",
}
COMMANDS = {
    **READ_COMMANDS,
    "sniffbeacon": "Start a bounded Wi-Fi access point scan",
    "sniffbt": "Start a bounded BLE discovery scan",
    "stopscan": "Stop the active scan and wait for its reply",
    "reboot": "Restart the ESP32 from the Reboot tile",
}


class UsbError(OSError):
    pass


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


def machine_info(reply, transaction):
    for raw in reply.splitlines():
        line = raw.lstrip(b"> ")
        if not line.startswith(MACHINE_PREFIX):
            continue
        try:
            message = json.loads(line[len(MACHINE_PREFIX):])
        except (ValueError, UnicodeError):
            continue
        if (isinstance(message, dict) and message.get("tx") == transaction.decode("ascii")
                and message.get("command") == "protocolinfo" and message.get("status") == "success"
                and message.get("protocol") == 1):
            return message
    return None


def console_read(command, baud, stop):
    if command not in READ_COMMANDS:
        raise UsbError("Command unavailable in Icarus")
    machine = command == "protocolinfo --machine <transaction-id>"
    transaction = str(time.monotonic_ns() % 100000000).encode()
    wire = b"protocolinfo --machine " + transaction if machine else command.encode("ascii")
    with serial_link(baud) as (send, read):
        if stop.is_set():
            raise UsbError("Request cancelled")
        send(wire + b"\n")
        buffer = bytearray()
        deadline = time.monotonic() + 2.2
        limit = 8192 if command == "help" else MAX_REPLY
        while not stop.is_set() and time.monotonic() < deadline and len(buffer) < limit:
            buffer.extend(read(100))
            if machine:
                frame = machine_info(buffer, transaction)
                if frame:
                    capabilities = frame.get("capabilities", [])
                    return ("Marauder protocol 1 · transaction matched",
                            f"Firmware: {frame.get('firmware') or 'Unavailable'}",
                            *(f"Capability: {item}" for item in capabilities if isinstance(item, str)))
            elif buffer.rstrip().endswith(b">"):
                reply = tuple(clean_line(line) for line in buffer.splitlines())
                echo = "#" + command
                if echo in reply:
                    output = reply[reply.index(echo) + 1:]
                    if command == "help":
                        advertised = {line.split(maxsplit=1)[0] for line in output if line}
                        if not {"sniffbeacon", "sniffbt", "list"}.issubset(advertised):
                            continue
                        return tuple(f"{name} · {note}"[:110] for name, note in COMMANDS.items()
                                     if name.split()[0] in advertised) or ("No diagnostic entries advertised",)
                    return tuple(MAC.sub("[address hidden]", line)[:110] for line in output
                                 if line and not (command == "settings" and re.search(
                                     r"pass(word|phrase)?|secret|token|credential", line, re.I))) or ("No rows returned",)
    raise UsbError("Request cancelled" if stop.is_set() else "Timed out waiting for the firmware reply")

@dataclass(frozen=True)
class Observation:
    name: str
    rssi: int
    channel: int | None = None
    address: str = ""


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


def cached_inventory(mode, send, read, cancelled):
    # Read only the two inventory lists when the live stream yields no rows.
    send(b"list -a\n" if mode == "wifi" else b"list -b\n")
    matcher = CACHED_AP if mode == "wifi" else CACHED_BLE
    reply = bytearray()
    deadline = time.monotonic() + 1.2
    while not cancelled.is_set() and time.monotonic() < deadline and len(reply) < MAX_REPLY:
        reply.extend(read(100))
        if reply.rstrip().endswith(b">"):
            break
    seen = []
    for line in reply.splitlines():
        match = matcher.fullmatch(clean_line(line))
        if not match:
            continue
        if mode == "wifi":
            channel, name, rssi = match.groups()
            if 1 <= int(channel) <= 14:
                seen.append(Observation(name[:48] or "Hidden network", int(rssi), int(channel)))
        else:
            seen.append(bluetooth_observation(*match.groups()))
    return tuple(sorted(seen, key=lambda item: -item.rssi)[:64])


def scan(mode, baud, cancelled, publish):
    seen = {}
    with serial_link(baud) as (send, read):
        pending = b""
        sent = False
        try:
            if cancelled.is_set():
                return False
            send(SCAN_COMMANDS[mode])
            sent = True
            deadline = time.monotonic() + SCAN_SECONDS
            next_update = 0
            while not cancelled.is_set() and time.monotonic() < deadline:
                parts = re.split(rb"[\r\n]+", pending + read(120))
                pending = parts.pop()[-512:]
                for line in parts:
                    record = parse_observation(mode, line[:512])
                    if record:
                        key = record.address or record.name
                        if key in seen or len(seen) < 64:
                            seen[key] = record
                if time.monotonic() >= next_update:
                    publish(tuple(sorted(seen.values(), key=lambda item: -item.rssi)))
                    next_update = time.monotonic() + .25
        finally:
            if sent:
                send(b"stopscan\n")
                stopped = b""
                timeout = time.monotonic() + 1
                while time.monotonic() < timeout:
                    stopped = (stopped + read(100))[-1024:]
                    if b"Stopping WiFi tran/recv" in stopped:
                        break
                else:
                    raise UsbError("ESP32 did not acknowledge scan stop")
        if not seen and not cancelled.is_set():
            cached = cached_inventory(mode, send, read, cancelled)
            if cached:
                publish(cached)
                return True
    publish(tuple(sorted(seen.values(), key=lambda item: -item.rssi)))
    return False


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
    recon_status: str = ""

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

    def toggle_scan(self, mode):
        with self.lock:
            if self.state.active_scan or self.pending in SCAN_COMMANDS:
                if self.pending in SCAN_COMMANDS:
                    self.pending = ""
                self.cancel_scan.set()
                return
            if self.active or self.pending:
                return
            if mode not in SCAN_COMMANDS:
                return
            if dict(self.state.fields).get("SD Card") != "Not Connected":
                self.state = replace(self.state, **{
                    mode: ScanResult("Scan needs an identified ESP32 with no capture card", self.state.result(mode).observations)
                })
                return
            self.cancel_scan.clear()
            self.pending = mode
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

    def execute(self, command):
        if command == "stopscan":
            if not self.state.active_scan:
                return "No active scan"
            self.stop_scan()
            return ""
        if command not in COMMANDS:
            return "Command unavailable in Icarus"
        if command == "reboot":
            return "Open the Reboot tile to confirm"
        with self.lock:
            if self.active or self.pending:
                return "Wait for the current request to finish"
            if dict(self.state.fields).get("Version") != "v1.21.1":
                return "Connect a verified Marauder v1.21.1 device"
        if command in ("sniffbeacon", "sniffbt"):
            mode = "wifi" if command == "sniffbeacon" else "ble"
            if dict(self.state.fields).get("SD Card") != "Not Connected":
                return "Discovery requires a device with no capture card"
            self.toggle_scan(mode)
        else:
            with self.lock:
                self.pending = ("console", command)
            self.wake.set()
        return ""

    def update(self, message="", **changes):
        if message:
            changes["activity"] = (*self.state.activity, message)[-24:]
        self.state = replace(self.state, **changes)

    def run_discovery(self, mode, baud, combined=False):
        label = "Wi-Fi" if mode == "wifi" else "Bluetooth"

        def publish(records):
            if self.state.result(mode).observations != records:
                self.update(**{mode: ScanResult("Scanning…", records)})

        self.update(f"{label} inventory started", active_scan=mode, console_status=f"{label} discovery running…",
                    console=(*self.state.console, "$ " + SCAN_COMMANDS[mode].decode().strip())[-48:],
                    **{mode: ScanResult("Scanning…")})
        if combined:
            self.update(recon_status=f"Recon · {label} discovery")
        complete = False
        try:
            cached = scan(mode, baud, self.cancel_scan, publish)
            if not self.state.result(mode).observations and not self.cancel_scan.wait(.35):
                self.update(**{mode: ScanResult("Scanning again…")})
                cached = scan(mode, baud, self.cancel_scan, publish)
            records = self.state.result(mode).observations
            status = f"{len(records)} found" if records else "No observations this scan"
            if cached:
                status = f"{len(records)} in device cache"
            if self.cancel_scan.is_set():
                status = f"Stopped · {status}"
            complete = True
        except OSError as error:
            status = str(error)
        self.update(f"{label} · {status}", console_status=f"{label} · {status}",
                    console=(*self.state.console, f"{label} · {status}")[-48:],
                    **{mode: replace(self.state.result(mode), status=status)})
        return complete

    def restart_board(self, baud):
        self.update(status="Restarting ESP32…", fields=(), lines=(), wifi=ScanResult(), ble=ScanResult(), recon_status="")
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
                else:
                    self.run_discovery(request, baud)
                with self.lock:
                    self.update(active_scan="")
                    self.active = False
            elif request == "reboot":
                self.restart_board(baud)
                with self.lock:
                    self.active = False
            elif isinstance(request, tuple):
                _, command = request
                self.update(console_status="Waiting for firmware…",
                            console=(*self.state.console, "$ " + command)[-48:])
                try:
                    lines = console_read(command, baud, self.stop)
                    status = "Firmware replied"
                except OSError as error:
                    status = str(error)
                    lines = (status,)
                with self.lock:
                    self.update(console_status=status, console=(*self.state.console, *lines)[-48:])
                    self.active = False
            elif request:
                with self.lock:
                    if ports != previous:
                        self.update(wifi=ScanResult(), ble=ScanResult(), console=(), console_status="", recon_status="")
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
                                wifi=ScanResult(), ble=ScanResult(), console=(), console_status="", recon_status="")
            previous = ports
            self.wake.wait(.65)
            self.wake.clear()

    def close(self):
        self.stop.set()
        self.cancel_scan.set()
        self.wake.set()
        self.worker.join(1.25)
