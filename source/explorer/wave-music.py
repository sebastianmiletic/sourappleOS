"""Use the same player from the side menu and the music app."""
import sys
from music_store import player, watch_player

if sys.argv[1] == "watch":
    watch_player()
else:
    player(sys.argv[1])
