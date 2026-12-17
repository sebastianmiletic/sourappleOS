"""Present pre-rendered power artwork on the RG35XX Pro framebuffer."""

from pathlib import Path
import os
import sys

FB = Path("/sys/class/graphics/fb0")
WIDTH, HEIGHT = 640, 480


def show(role):
    if role not in ("shutdown", "reboot"):
        return False
    try:
        stride = int((FB / "stride").read_text())
        bits = int((FB / "bits_per_pixel").read_text())
        x, y = map(int, (FB / "pan").read_text().split(","))
        width, height = map(int, (FB / "virtual_size").read_text().split(","))
        if (x or y < 0 or width != WIDTH or height < y + HEIGHT
                or (bits, stride) not in ((16, WIDTH * 2), (32, WIDTH * 4))):
            return False
        source = Path(__file__).with_name("power-" + role + "-" + str(bits) + ".raw")
        frame = source.read_bytes()
        if len(frame) != stride * HEIGHT:
            return False
        with open("/dev/fb0", "r+b", buffering=0) as framebuffer:
            return os.pwrite(framebuffer.fileno(), frame, y * stride) == len(frame)
    except (OSError, ValueError):
        return False


if __name__ == "__main__":
    sys.exit(0 if len(sys.argv) == 2 and show(sys.argv[1]) else 1)
