from pathlib import Path
from PIL import Image
import base64
import io
import json
import sys

here = Path(__file__).resolve().parent
work = here.parent
downloads = Path("/Users/sebastianmiletic/Downloads")
style = here / "epic-cody"

def data(path, crop=None):
    if crop is not None:
        buffer = io.BytesIO()
        with Image.open(path) as image:
            image.crop(crop).save(buffer, format="PNG")
        payload = buffer.getvalue()
    else:
        payload = path.read_bytes()
    mime = "image/jpeg" if path.suffix == ".jpg" else "image/png"
    if path.suffix == ".gif":
        mime = "image/gif"
    if path.suffix == ".otf":
        mime = "font/otf"
    return f"data:{mime};base64," + base64.b64encode(payload).decode()

home = [
    {"name": name, "sprite": data(work / f"mugar-build/home-sprites/{key}.png"),
     "footer": data(work / "mugar-build/home-chrome/top-footer.png")}
    for key, name in [
        ("history", "History"), ("explore", "Explore"), ("collection", "Favourites"),
        ("apps", "Applications"), ("balatro", "Balatro"),
        ("terminal", "Mustard Terminal"),
        ("fishy", "Sharky Pro"),
        ("chlamydia", "Chlamydia"), ("opencloud", "OpenCloud"),
    ]
]
library_art = work / "wave-art-stage"
def games(catalogue, entries):
    previews = library_art / catalogue / "preview"
    return [{"name": name, "art": data(next(previews.glob(pattern)))}
            for name, pattern in entries if any(previews.glob(pattern))]

systems = [
    {"name": "PlayStation", "art": data(style / "systems/psx.jpg"), "games": [
        {"name": "R4 Ridge Racer Type 4", "art": data(here / "epic-v-reference/r4-preview.png")},
        {"name": "Tekken 3 (USA)", "art": data(here / "epic-v-reference/tekken3-preview.png")},
    ]},
    {"name": "PlayStation Portable", "art": data(style / "systems/psp.jpg"), "games": [
        *games("Sony PlayStation Portable", [
            ("Burnout Legends", "Burnout Legends*"), ("Asphalt Urban GT 2", "*Urban GT 2*"),
            ("F1 2009", "F1 2009*"),
        ]),
    ]},
    {"name": "Nintendo DS", "art": data(style / "systems/nds.jpg"), "games": games("Nintendo DS", [
        ("Pokémon White Version", "Pokemon - White Version (*"),
        ("Pokémon Platinum Version", "Pokemon - Platinum Version*"),
        ("Mario Kart DS", "Mario Kart DS*"),
    ])},
]

page = r"""<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>WaveOS Preview</title>
<style>
@font-face { font-family: Bebas; src: url(BEBAS_DATA); }
@font-face { font-family: Acre; src: url(ACRE_DATA); }
:root { color-scheme: dark; font-family: system-ui, sans-serif; background: #17171a; color: #f0eff2; }
* { box-sizing: border-box; }
[hidden] { display: none !important; }
body { margin: 0; padding: 34px clamp(16px, 3vw, 44px); }
main { max-width: 1330px; margin: auto; }
h1 { margin: 0 0 8px; font-size: clamp(25px, 3vw, 38px); }
p { margin: 0; color: #b9b8be; font-size: 15px; }
.gallery { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 25px; margin-top: 27px; }
section { min-width: 0; }
h2 { margin: 0 0 11px; font-size: 16px; }
.screen { position: relative; width: 100%; aspect-ratio: 4 / 3; overflow: hidden; background: #232323; border: 1px solid #37373d; container-type: inline-size; box-shadow: 0 12px 34px #09090b88; }
.screen:focus-visible { outline: 2px solid #9dbfcd; outline-offset: 3px; }
img { display: block; }
.clock, .battery { position: absolute; top: 2%; font-size: 3.125cqw; font-weight: 600; }
.clock { left: 50%; transform: translateX(-50%); }
#home { background: center / cover url(WALL_DATA); }
.gallery figure { margin: 0; }
.gallery figure img { width: 100%; border: 1px solid #37373d; }
.gallery figcaption { margin-top: 9px; color: #b9b8be; }
.logo { position: absolute; top: 1.65%; left: 1.7%; width: 8.125%; }
.battery { right: 2.4%; }
.home-strip { position: absolute; inset: 11.04% 0 17.29%; overflow: hidden; }
.home-card { position: absolute; top: 54.36%; left: 50%; width: 41.875%; transform-origin: center; will-change: transform, filter; }
.home-footer { position: absolute; inset: auto 0 0; width: 100%; }
.game-frame { pointer-events: none; }
.system-art, .game-frame, .game-art, .game-panel { position: absolute; inset: 0; width: 100%; height: 100%; }
.count, .help, .game-heading, .full-title { position: absolute; margin: 0; }
.count { left: .31%; top: 61.67%; color: #ffae00; font: 400 3.75cqw Bebas, sans-serif; }
.help { right: 1.56%; bottom: 1.7%; color: #fff; text-transform: uppercase; font: 400 2.1875cqw Acre, sans-serif; white-space: pre; }
.system-help { left: 1.25%; color: #8f8f8f; }
.game-panel { background: #000; }
.game-art { inset: 0 0 auto auto; width: 72.3%; height: 100%; object-fit: cover; }
.game-heading { left: 2%; top: 10%; color: #fff; font: 400 2.35cqw Acre, sans-serif; z-index: 1; }
.game-list { position: absolute; left: 0; top: 12.083%; width: 31.875%; font: 400 2.1875cqw Acre, sans-serif; }
.game-list > div { height: 4.53125cqw; line-height: 4.53125cqw; overflow: hidden; white-space: nowrap; padding: 0 .9375cqw; color: #585858; position: relative; cursor: pointer; }
.game-list > .selected { background: #1c1c1c; color: #ffae00; }
.game-list > .favourite::after { content: "*"; position: absolute; left: 92%; color: #ffae00; }
.full-title { display: block; z-index: 1; top: 16%; left: 2%; width: 75%; color: white; font: 400 9cqw/.96 Bebas, sans-serif; text-transform: uppercase; }
.game-frame { display: none; }
.game-list { display: none; }
.game-panel::after { content: ""; position: absolute; inset: 0; background: linear-gradient(90deg, #000 15%, #000 28%, transparent 77%); pointer-events: none; }
.game-panel .help { z-index: 1; right: auto; left: 2%; }
.search-panel { position: absolute; inset: 0; padding: 5%; background: #14202b; z-index: 4; }
.search-panel input { width: 100%; padding: .65em; font: inherit; }
.search-panel button { margin: 3px 0; display: block; }
.game-panel.full { background: #111; }
.game-panel.full .game-art { inset: 0; width: 100%; height: 100%; object-fit: cover; }
.game-panel.full .game-frame, .game-panel.full .game-list { display: none; }
.game-panel.full::after { position: absolute; inset: 0; content: ""; background: linear-gradient(#000b, transparent 18%, transparent 64%, #000e); pointer-events: none; }
.game-panel.full :is(.game-heading, .help, .full-title) { z-index: 1; }
.game-panel.full .game-heading { left: 3.75%; right: auto; top: 4%; color: white; font: 600 3.125cqw system-ui, sans-serif; text-transform: none; }
.game-panel.full .full-title { display: block; bottom: 9%; left: 3.75%; font: 600 4.06cqw system-ui, sans-serif; }
.actions { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-top: 13px; }
.actions span { margin-left: 4px; color: #c6c5cc; font-size: 14px; }
button { padding: 7px 11px; border-radius: 6px; background: #25252a; border: 1px solid #414148; color: inherit; cursor: pointer; font: inherit; }
button:hover { background: #35353d; }
button:disabled { opacity: .4; cursor: default; }
@media (max-width: 760px) { .gallery { grid-template-columns: 1fr; } }
</style>
<main>
<h1>WaveOS preview</h1>
<p>Use the arrows to slide Home tiles or choose a console. Press Enter to open the game list.</p>
<div class="gallery">
<section>
  <h2>WaveOS Home</h2>
  <div class="screen" id="home" tabindex="0" aria-label="WaveOS Home carousel">
    <img class="logo" src="LOGO_DATA" alt="WaveOS"><span class="clock">12:49 PM</span><span class="battery">▰ 80%</span>
    <div id="home-strip" class="home-strip" aria-hidden="true"></div>
    <img id="home-footer" class="home-footer" alt="">
  </div>
  <div class="actions">
    <button id="home-prev" aria-label="Previous Home tile">←</button>
    <button id="home-next" aria-label="Next Home tile">→</button>
    <button id="home-open">Open</button>
    <span id="home-label" aria-live="polite"></span>
  </div>
</section>
<section>
  <h2>Epic Cody RG351V Explorer</h2>
  <div class="screen" id="explorer" tabindex="0" aria-label="Epic Cody console and game chooser">
    <div id="system-panel">
      <img class="system-art" id="system-art" alt="">
      <p class="count" id="system-count"></p>
      <p class="help system-help">A  SELECT     ‹ ›  CHOOSE     Y  SEARCH</p>
    </div>
    <div id="search-panel" class="search-panel" hidden><h2>Search Explorer</h2><input id="search-entry" placeholder="Press Enter to type" aria-label="Game name"><div id="search-results"></div></div>
    <div id="game-panel" class="game-panel" hidden>
      <img class="game-art" id="game-art" alt="">
      <img class="game-frame" src="FRAME_DATA" alt="">
      <p class="game-heading" id="game-heading"></p>
      <div class="game-list" id="game-list"></div>
      <p class="full-title" id="game-title"></p>
      <p class="help" id="game-help"></p>
    </div>
  </div>
  <div class="actions">
    <button id="explore-prev" aria-label="Previous item">←</button>
    <button id="explore-next" aria-label="Next item">→</button>
    <button id="explore-enter">A Open</button>
    <button id="explore-back" hidden>B Consoles</button>
    <button id="game-favourite" hidden>X Add favourite</button>
    <button id="explore-search">Y Search</button>
  </div>
</section>
</div>
<div class="gallery">
  <figure><img src="EDITOR_DATA" alt="Customize header options on the handheld"><figcaption>Home editor on the handheld</figcaption></figure>
  <figure><img src="CLOUD_DATA" alt="OpenCloud running on the handheld"><figcaption>OpenCloud on the handheld</figcaption></figure>
</div>
</main>
<script>
const tiles = HOME_DATA;
const systems = SYSTEM_DATA;
const byId = id => document.getElementById(id);
const home = byId('home');
const explorer = byId('explorer');
const sprites = tiles.map(tile => {
    const image = document.createElement('img');
    image.className = 'home-card';
    image.src = tile.sprite;
    image.alt = '';
    byId('home-strip').append(image);
    return image;
});
let homeIndex = 0;
let homePosition = 0;
let animation = 0;
function paintTiles(position) {
    homePosition = position;
    sprites.forEach((card, index) => {
        const offset = index - position;
        const distance = Math.min(1, Math.abs(offset));
        card.style.transform = 'translate(-50%, -50%) translateX(' + (100 * 206 / 268 * offset) +
            '%) scale(' + (1 - .383 * distance) + ')';
        card.style.filter = 'brightness(' + (1 - .45 * distance) + ')';
    });
}
function moveHome(delta) {
    const next = Math.max(0, Math.min(tiles.length - 1, homeIndex + delta));
    if (next === homeIndex) return;
    homeIndex = next;
    renderHomeLabels();
    cancelAnimationFrame(animation);
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) {
        paintTiles(next);
        return;
    }
    const start = performance.now();
    const from = homePosition;
    function frame(now) {
        const t = Math.min(1, Math.max(0, (now - start) / 230));
        paintTiles(from + (next - from) * (1 - (1 - t) ** 3));
        if (t < 1) animation = requestAnimationFrame(frame);
    }
    animation = requestAnimationFrame(frame);
}
function renderHomeLabels() {
    const tile = tiles[homeIndex];
    byId('home-label').textContent = tile.name;
    byId('home-footer').src = tile.footer;
    byId('home-prev').disabled = homeIndex === 0;
    byId('home-next').disabled = homeIndex === tiles.length - 1;
    byId('home-open').disabled = homeIndex !== 0;
}

let systemIndex = 0;
let gameIndex = 0;
let choosingGames = false;
let full = false;
const favourites = new Set();
function renderExplorer() {
    const system = systems[systemIndex];
    byId('system-panel').hidden = choosingGames;
    byId('game-panel').hidden = !choosingGames;
    byId('explore-enter').hidden = choosingGames;
    byId('explore-back').hidden = !choosingGames;
    byId('game-favourite').hidden = !choosingGames;
    if (!choosingGames) {
        byId('system-art').src = system.art;
        byId('system-art').alt = system.name;
        byId('system-count').textContent = system.games.length +
            (system.games.length === 1 ? ' DEMO GAME' : ' DEMO GAMES');
        return;
    }
    const game = system.games[gameIndex];
    byId('game-art').src = game.art;
    byId('game-art').alt = game.name;
    byId('game-heading').textContent = system.name;
    byId('game-title').textContent = game.name;
    byId('game-panel').classList.toggle('full', full);
    byId('game-list').replaceChildren(...system.games.map((item, index) => {
        const row = document.createElement('div');
        row.textContent = item.name;
        row.classList.toggle('selected', index === gameIndex);
        row.classList.toggle('favourite', favourites.has(item.name));
        row.onclick = () => { gameIndex = index; renderExplorer(); };
        return row;
    }));
    const toggle = favourites.has(game.name) ? 'Remove favourite' : 'Add favourite';
    byId('game-favourite').textContent = 'X ' + toggle;
    byId('game-help').textContent = 'A  PLAY    X  ' + toggle + '    ' +
        'Y  SEARCH    B  BACK';
}
function moveExplorer(delta) {
    if (choosingGames) {
        const count = systems[systemIndex].games.length;
        gameIndex = (gameIndex + delta + count) % count;
    } else {
        systemIndex = (systemIndex + delta + systems.length) % systems.length;
        gameIndex = 0;
    }
    renderExplorer();
}
function enter() {
    choosingGames = true;
    renderExplorer();
    explorer.focus();
}
function back() {
    if (full) full = false;
    else choosingGames = false;
    renderExplorer();
}
function toggleFavourite() {
    const game = systems[systemIndex].games[gameIndex].name;
    if (favourites.has(game)) favourites.delete(game);
    else favourites.add(game);
    renderExplorer();
}
function toggleFull() {
    full = !full;
    renderExplorer();
}
function openExplore() {
    if (homeIndex !== 0) return;
    choosingGames = full = false;
    renderExplorer();
    explorer.focus();
}
byId('home-prev').onclick = () => moveHome(-1);
byId('home-next').onclick = () => moveHome(1);
byId('home-open').onclick = openExplore;
byId('explore-prev').onclick = () => moveExplorer(-1);
byId('explore-next').onclick = () => moveExplorer(1);
byId('explore-enter').onclick = enter;
byId('explore-back').onclick = back;
byId('game-favourite').onclick = toggleFavourite;
function toggleSearch() {
    const panel = byId('search-panel');
    panel.hidden = !panel.hidden;
    if (!panel.hidden) {
        byId('search-entry').value = '';
        byId('search-results').replaceChildren();
    }
    explorer.focus();
}
byId('explore-search').onclick = toggleSearch;
byId('search-entry').addEventListener('input', () => {
    const query = byId('search-entry').value.toLowerCase().trim();
    const hits = [];
    if (query) systems.forEach((system, i) => system.games.forEach((game, j) => {
        if (!game.name.toLowerCase().includes(query)) return;
        const button = document.createElement('button');
        button.textContent = game.name;
        button.onclick = () => {systemIndex = i; gameIndex = j; toggleSearch(); enter();};
        hits.push(button);
    }));
    byId('search-results').replaceChildren(...hits);
});
home.addEventListener('keydown', event => {
    if (event.key === 'Enter') openExplore();
    else if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
        event.preventDefault();
        moveHome(event.key === 'ArrowLeft' ? -1 : 1);
    }
});
explorer.addEventListener('keydown', event => {
    const key = event.key.toLowerCase();
    if (!byId('search-panel').hidden) {
        if (key === 'escape' || (key === 'y' && event.target !== byId('search-entry'))) toggleSearch();
        else if (key === 'enter') byId('search-entry').focus();
        return;
    }
    if (key === 'y') toggleSearch();
    else if (['arrowleft', 'arrowright', 'arrowup', 'arrowdown'].includes(key)) {
        event.preventDefault();
        moveExplorer(key === 'arrowleft' || key === 'arrowup' ? -1 : 1);
    } else if ((key === 'enter' || key === 'a') && !choosingGames) enter();
    else if (key === 'escape' || key === 'b') back();
    else if (choosingGames && key === 'x') toggleFavourite();
});
paintTiles(0);
renderHomeLabels();
renderExplorer();
</script>
</html>
"""
values = {
    "HOME_DATA": json.dumps(home), "SYSTEM_DATA": json.dumps(systems),
    "BEBAS_DATA": data(style / "BebasNeue.otf"), "ACRE_DATA": data(style / "Acre.otf"),
    "BACKGROUND_DATA": data(style / "background.png"), "FRAME_DATA": data(style / "game-frame.png"),
    "LOGO_DATA": data(work / "mugar-build/wave-brand/WaveOS-Wave.gif"),
    "WALL_DATA": data(work / "mugar-build/home-wallpapers/wall-Aubergine.png"),
    "EDITOR_DATA": data(here / "wave-editor-header.png"),
    "CLOUD_DATA": data(here / "wave-opencloud-live.png"),
}
for placeholder, payload in values.items():
    page = page.replace(placeholder, payload)
output = Path(sys.argv[1]) if len(sys.argv) > 1 else downloads / "WaveOS Preview.html"
output.write_text(page)
print(output)
