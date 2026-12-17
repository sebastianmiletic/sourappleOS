"""Controller-friendly, non-blocking OS update settings."""
import json
from pathlib import Path
import subprocess
import time

STATUS = Path('/run/sourapple-update-status.json')
UPDATER = '/opt/sourapple/update.py'
START_REQUEST = Path('/run/sourapple-update-start')
BASE = (16, 20, 29)
CARD = (30, 38, 52)
TEXT = (237, 242, 249)
MUTED = (170, 184, 205)
ACCENT = (187, 209, 242)


class Updates:
    frame_interval = .25

    def __init__(self, screen):
        self.screen = screen
        self.index = 0
        self.process = None
        self.status = {}
        self.refresh()
        try:
            accepted = START_REQUEST.read_text().strip()
            START_REQUEST.unlink()
        except OSError:
            accepted = ''
        if accepted and self.status.get('state') == 'available' and self.status.get('tag') == accepted:
            self.start('queue', accepted)
        elif not self.status or self.status.get('state') in ('offline', 'error'):
            self.start('check')

    def refresh(self):
        try:
            self.status = json.loads(STATUS.read_text())
        except (OSError, ValueError):
            self.status = {}
        if self.process is not None and self.process.poll() is not None:
            self.process = None
        self.index = min(self.index, len(self.options()) - 1)

    def start(self, *arguments):
        if self.process is None:
            self.process = subprocess.Popen(['python3', UPDATER, *arguments],
                                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def options(self):
        state = self.status.get('state')
        if self.process is not None:
            return ('Back',)
        if state == 'available':
            return ('Download and verify update', 'Check for updates')
        if state == 'queued':
            return ('Restart and install', 'Back')
        if state in ('checking', 'downloading') or self.process is not None:
            return ('Back',)
        return ('Check for updates', 'Back')

    def animating(self):
        return True

    def handle(self, key):
        self.refresh()
        if key in ('back', 'home'):
            return False
        options = self.options()
        if key in ('up', 'down'):
            self.index = (self.index + (1 if key == 'down' else -1)) % len(options)
        elif key == 'select':
            chosen = options[self.index]
            if chosen == 'Check for updates':
                self.start('check')
            elif chosen == 'Download and verify update':
                self.start('queue', self.status['tag'])
            elif chosen == 'Restart and install':
                Path('/run/sourapple-update-reboot').touch()
                return False
            elif chosen == 'Back':
                return False
        return True

    def draw(self):
        self.refresh()
        d = self.screen
        state = self.status.get('state', 'checking')
        labels = {'checking': 'Checking for updates…', 'available': 'Update available',
                  'current': 'SourAppleOS is up to date', 'queued': 'Ready to install',
                  'downloading': 'Downloading and verifying…', 'offline': 'Connect to Wi-Fi',
                  'unsupported': 'Base firmware unsupported', 'error': 'Could not check or install update'}
        d.box(0, 0, 640, 480, BASE)
        d.rounded(12, 8, 616, 48, 14, CARD)
        d.text('System Updates', 28, 20, 23, TEXT)
        d.text('Installed ' + self.status.get('installed', '—'), 612, 25, 15, MUTED, align='right')
        d.rounded(20, 76, 600, 166, 23, CARD)
        d.text(labels.get(state, 'Update status'), 38, 93, 25, TEXT)
        tag = self.status.get('tag', '')
        if tag:
            d.text('Version ' + tag.rsplit('-v', 1)[-1], 38, 137, 19, ACCENT)
        if self.status.get('size'):
            d.text(f"{self.status['size'] / 1048576:.1f} MB", 600, 139, 17, MUTED, align='right')
        if self.status.get('summary') and state in ('available', 'queued', 'downloading'):
            from textwrap import wrap
            for row, line in enumerate(wrap(self.status['summary'], 63)[:2]):
                d.text(line, 38, 171 + row * 23, 16, MUTED, max_width=562)
        elif self.status.get('message'):
            d.text(self.status['message'][:65], 38, 171, 15, MUTED)
        elif self.status.get('checked'):
            d.text('Last checked ' + time.strftime('%H:%M', time.localtime(self.status['checked'])), 38, 178, 15, MUTED)
        for index, label in enumerate(self.options()):
            y = 258 + index * 58
            d.rounded(20, y, 600, 49, 16, (52, 62, 82) if index == self.index else CARD)
            d.text(label, 40, y + 13, 19, TEXT)
        d.text('Checks automatically when Wi-Fi connects', 22, 392, 16, MUTED)
        d.draw_line(20, 436, 620, 436, (63, 74, 94))
        d.text('A Select     B Back', 22, 450, 16, MUTED)
