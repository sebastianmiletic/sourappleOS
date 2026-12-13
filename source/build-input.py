"""Patch the pinned muOS input service to redirect Menu only during a game."""
from pathlib import Path
import sys

path = Path(sys.argv[1])
source = path.read_text()
source = source.replace("#include <sys/ioctl.h>", "#include <sys/ioctl.h>\n#include <sys/socket.h>\n#include <sys/un.h>", 1)
source = source.replace("    int physical_locked;", "    int physical_locked;\n    int menu_redirected;", 1)
anchor = "static void send_key(struct gamepad *gp, const unsigned short code) {"
bridge = """static int redirect_menu(const int value) {
    const struct sockaddr_un target = {.sun_family = AF_UNIX, .sun_path = "/run/sourapple-game-home.sock"};
    const int fd = socket(AF_UNIX, SOCK_DGRAM | SOCK_NONBLOCK | SOCK_CLOEXEC, 0);
    if (fd < 0) return 0;
    const char event = value ? '1' : '0';
    const int redirected = sendto(fd, &event, 1, MSG_NOSIGNAL, (const struct sockaddr *) &target, sizeof(target)) == 1;
    close(fd);
    return redirected;
}

"""
if source.count(anchor) != 1:
    raise RuntimeError("Could not find the input service key handler")
source = source.replace(anchor, bridge + anchor, 1)
source = source.replace("""    gp->key_sent[code] = (signed char) value;
    emit_event(gp, EV_KEY, code, value);""", """    gp->key_sent[code] = (signed char) value;
    if (code == BTN_MODE) {
        if (value && access("/run/sourapple-native-menu", F_OK) != 0) {
            gp->menu_redirected = redirect_menu(value);
            if (gp->menu_redirected) return;
        } else if (!value && gp->menu_redirected) {
            gp->menu_redirected = 0;
            redirect_menu(value);
            return;
        }
    }
    emit_event(gp, EV_KEY, code, value);""", 1)
path.write_text(source)
