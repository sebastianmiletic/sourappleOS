"""Small controller keyboard for the handheld's local apps."""

KEYS = "abcdefghij", "klmnopqrst", "uvwxyz0123", "456789-_. "
COLUMNS = len(KEYS[0])


class ControllerText:
    def __init__(self, value="", keys=KEYS):
        self.value = value
        self.keys = keys
        self.row = self.column = 0
        self.uppercase = False

    def handle(self, key):
        if key == "left":
            self.column = (self.column - 1) % COLUMNS
        elif key == "right":
            self.column = (self.column + 1) % COLUMNS
        elif key == "up":
            self.row = (self.row - 1) % len(self.keys)
        elif key == "down":
            self.row = (self.row + 1) % len(self.keys)
        elif key == "select" and len(self.value) < 96:
            letter = self.keys[self.row][self.column]
            self.value += letter.upper() if self.uppercase else letter
        elif key == "edit":
            self.value = self.value[:-1]
        elif key == "erase":
            self.uppercase = not self.uppercase

    def draw(self, screen, title):
        screen.rounded(16, 63, 608, 350, 12, (18, 23, 34))
        screen.text(title, 35, 79, 22)
        screen.text(self.value[-46:] + "_", 35, 120, 20, max_width=565)
        for row, letters in enumerate(self.keys):
            for column, letter in enumerate(letters):
                x, y = 34 + column * 57, 171 + row * 54
                focused = (row, column) == (self.row, self.column)
                screen.rounded(x, y, 51, 44, 6, (63, 81, 117) if focused else (32, 40, 57))
                label = letter.upper() if self.uppercase else letter
                screen.text(label if letter != " " else "␣", x + 25, y + 8, 21, align="center")
        screen.text("A Type    X Delete    Y Shift    Start Submit    B Back", 35, 386, 15)
