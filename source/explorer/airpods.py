"""Read and set listening modes on connected AirPods via their accessory channel."""
from ctypes import CDLL, get_errno, c_int, c_size_t, c_char_p
import os
import socket
import struct
import time

MODES = {1: "Off", 2: "Noise Cancellation", 3: "Transparency", 4: "Adaptive"}
MODE_FRAME = bytes.fromhex("0400040009000d")
HANDSHAKE = bytes.fromhex("00000400010002000000000000000000")
FEATURES = bytes.fromhex("040004004d00ff00000000000000")
SUBSCRIBE = bytes.fromhex("040004000f00ffffffff")
HOST = bytes.fromhex("040004002900ffffffffffffffff")
# Bluetooth product IDs for AirPods Pro, Pro 2, Pro 3, Max, and AirPods 4 with ANC.
SUPPORTED = {"200e", "2014", "2024", "2027", "200a", "201f", "201b"}
ADAPTIVE = {"2014", "2024", "2027", "201b"}


def connect(address):
    # muOS Python has no AF_BLUETOOTH bindings, but can wrap the kernel socket.
    libc = CDLL(None, use_errno=True)
    libc.connect.argtypes = c_int, c_char_p, c_size_t
    fd = libc.socket(31, socket.SOCK_SEQPACKET | socket.SOCK_NONBLOCK | socket.SOCK_CLOEXEC, 0)
    if fd < 0:
        raise OSError(get_errno(), "Cannot open AirPods control socket")
    with_address = socket.socket(fileno=fd)
    endpoint = struct.pack("<HH6sHBx", 31, 0x1001, bytes.fromhex(address.replace(":", ""))[::-1], 0, 0)
    try:
        result = libc.connect(fd, endpoint, len(endpoint))
        if result < 0:
            import errno
            import select
            error = get_errno()
            if error == errno.EINPROGRESS:
                if not select.select([], [with_address], [], 1.5)[1]:
                    raise TimeoutError("AirPods control connection timed out")
                error = with_address.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)
            if error:
                raise OSError(error, os.strerror(error))
        with_address.settimeout(1.5)
        return with_address
    except BaseException:
        with_address.close()
        raise


def receive_mode(channel, wanted=None):
    deadline = time.monotonic() + 1.8
    while (remaining := deadline - time.monotonic()) > 0:
        channel.settimeout(remaining)
        packet = channel.recv(1024)
        if not packet:
            break
        if packet.startswith(MODE_FRAME) and len(packet) > len(MODE_FRAME):
            mode = packet[len(MODE_FRAME)]
            if mode in MODES and (wanted is None or mode == wanted):
                return mode
    raise OSError("AirPods did not confirm a listening mode")


def mode(address, requested=None):
    # Packet definitions verified against connected AirPods 4 (ANC).
    # https://github.com/AlexAli29/auricle/blob/main/docs/PROTOCOL.md
    with connect(address) as channel:
        for packet in (HANDSHAKE, FEATURES, SUBSCRIBE, HOST):
            channel.sendall(packet)
            time.sleep(.20)
        current = receive_mode(channel)
        if requested is None or current == requested:
            return current
        channel.sendall(MODE_FRAME + bytes((requested, 0, 0, 0)))
        return receive_mode(channel, requested)
