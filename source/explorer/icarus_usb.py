"""Read firmware diagnostics through the DevKit's CP2102 bridge."""

from contextlib import contextmanager
import ctypes as c
from dataclasses import dataclass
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


def identify(baud, stop):
    with bridge(baud) as (usb, handle):
        size = c.c_int()
        packet = c.create_string_buffer(512)

        def read(timeout):
            size.value = 0
            code = usb.libusb_bulk_transfer(handle, 0x81, packet, len(packet), c.byref(size), timeout)
            if code not in (0, -7):
                raise UsbError(f"USB read failed ({code})")
            return packet.raw[:size.value]

        for _ in range(4):
            if stop.is_set() or not read(50):
                break
        if stop.is_set():
            raise UsbError("Request cancelled")
        request = b"info\n"
        code = usb.libusb_bulk_transfer(handle, 0x01, request, len(request), c.byref(size), 400)
        if code or size.value != len(request):
            raise UsbError(f"USB write did not complete ({code})")
        reply = bytearray()
        deadline = time.monotonic() + 2
        while not stop.is_set() and time.monotonic() < deadline and len(reply) < MAX_REPLY:
            reply.extend(read(120))
            if reply.rstrip().endswith(b">"):
                break
        text = MAC.sub("[address hidden]", ANSI.sub("", reply[:MAX_REPLY].decode("ascii", "replace")))
        lines = tuple("".join(ch for ch in line if ch.isprintable())[:120] for line in text.splitlines())
        fields = tuple((key, value.strip()) for line in lines
                       for key, _, value in (line.partition(":"),) if key in FIELDS and value.strip())
        if not any(key == "Version" for key, _ in fields):
            raise UsbError("No firmware identification received")
        return fields, lines


@dataclass(frozen=True)
class DiagnosticState:
    status: str = "Looking for the CP2102…"
    fields: tuple = ()
    lines: tuple = ()


class Diagnostics:
    def __init__(self):
        self.state = DiagnosticState()
        self.baud = BAUD_RATES[0]
        self.stop, self.wake = Event(), Event()
        self.lock = Lock()
        self.pending = False
        self.active = False
        self.worker = Thread(target=self.run, daemon=True, name="icarus-usb")
        self.worker.start()

    def refresh(self, step=0):
        with self.lock:
            if self.active or self.pending:
                return
            self.baud = BAUD_RATES[(BAUD_RATES.index(self.baud) + step) % len(BAUD_RATES)]
            self.pending = True
        self.wake.set()

    def run(self):
        previous = None
        while not self.stop.is_set():
            ports = bridges()
            with self.lock:
                query = len(ports) == 1 and (ports != previous or self.pending)
                self.pending = False
                self.active = query
                baud = self.baud
            if query:
                self.state = DiagnosticState("Reading firmware information…")
                try:
                    fields, lines = identify(baud, self.stop)
                    self.state = DiagnosticState("Connected · CP2102", fields, lines)
                except OSError as error:
                    self.state = DiagnosticState(str(error))
                finally:
                    with self.lock:
                        self.active = False
            elif ports != previous:
                self.state = DiagnosticState("ESP32 disconnected" if not ports else "Connect only one CP2102")
            previous = ports
            self.wake.wait(.65)
            self.wake.clear()

    def close(self):
        self.stop.set()
        self.wake.set()
        self.worker.join(.25)
