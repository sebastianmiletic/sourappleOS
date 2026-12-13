<img src="assets/sourapple-mark.png" alt="SourApple pixel logo" width="76">

# sourappleOS for RG35XX Pro

sourappleOS is the Mugar-based theme and launcher for the RG35XX Pro running MustardOS 2606.0 Andromeda, build `db2a3bd0`. The restore process requires the official MustardOS image and then applies the sourappleOS overlay.

## On the handheld

<img src="docs/screenshots/home.png" alt="SourApple Home with Moonrise wallpaper" width="320"> <img src="docs/screenshots/explore.png" alt="PSP console page in Explore" width="320">

<img src="docs/screenshots/music.png" alt="SourApple Music on RG35XX Pro" width="320"> <img src="docs/screenshots/music-search.png" alt="Controller keyboard in SourApple Music" width="320">

<img src="docs/screenshots/icarus-connected.png" alt="Icarus dashboard connected to a CP2102 USB bridge" width="320"> <img src="docs/screenshots/wallpaper-gallery.png" alt="JDM collection in the wallpaper gallery" width="320">

## Restore to a new card

1. Verify the image with the published MustardOS checksum. From this folder, run `shasum -a 256 -c SHA256SUMS` to check the files against the saved build checksums.
2. Flash the compressed RG35XX Pro image in `base/` to the new card using an imaging tool. Let MustardOS finish its first boot and storage setup.
3. Enable SSH in MustardOS and connect the Mac and handheld to the same network. Run `./restore.sh root@HANDHELD_IP` and then `./update-handheld.sh root@HANDHELD_IP` on the Mac. Reboot the handheld when both finish.
4. Mustard Terminal opens a local shell. Once the ARM64 Codex CLI is installed, run `codex` from that shell. A new card needs its own Codex sign-in. Wave Terminal uses your SSH configuration for future VM access.

`restore.sh` checks the device and OS build, verifies the overlay and backs up the files it replaces. It does not flash or repartition the card. The official base image and the overlay are separate files. The repository contains source and the branding assets. The local build directory holds the firmware image, archives and private verification receipt.

The package includes the theme, console artwork, Quick controls, the in-game Pickles colour scheme, the Balatro menu and mod-manager source, and the two terminal launchers. Games, game saves, the purchased Balatro file, imported mods, authentication, Wi-Fi settings and SSH keys stay on the original card. PortMaster must install the game before applying the Balatro menu. Run this on the handheld after Balatro has built its handheld copy.

```sh
python3 /mnt/mmc/MUOS/theme/sourapple/explorer/balatro/install-menu.py
```

## Controls

- Home twice opens Quick controls. L1 and R1 switch tabs. Put music in `MUSIC/` on the SD card. Playback continues in apps and games. Highlight the music row in Quick controls and use A to play or pause and Left or Right to change tracks.
- While browsing consoles or games, Y opens the Search keyboard immediately or closes Search. Start switches between typing and results.
- Use Left/Right or L1/R1 to browse Home tiles. Press A to open the selected tile. Use the paintbrush to edit Home. A picks up or places a tile and Left or Right moves it. Up selects a header region. A toggles icons and B closes the list. Each region can show up to four items. Down reaches Wallpaper, Tile style, Font style and Font size. In the wallpaper gallery, L1/R1 switch collections, Y previews full-screen, A applies a selection to the editor, and X imports personal PNG, JPEG or WebP images from `MUOS/wallpapers`. Press Start in the editor to save.
- In Mustard Terminal, Select toggles the keyboard and Start submits the line. Open Terminal settings from the app tab in Quick controls. In the dedicated Codex session, `/tui` opens the full-screen interface and `/exit` returns to the shell. The handheld kernel lacks the namespace support required by Codex’s standard Linux sandbox. The dedicated launcher uses full filesystem access.
- Wave Terminal is listed under Applications and includes an OpenSSH client. `wave connect user@host` opens an SSH session. The future VM connection can also use a `wave-vm` alias in `/mnt/mmc/MUOS/development/wave-terminal/ssh.conf`.

- On Applications, press X on an app to pin it to Home. In Favourites, press Start on a game. To remove an optional tile, select it in Customize and press X.
- SourApple Music searches locally saved files, MP3Juices, Openverse and Apple’s music catalog. In Download, press Y to filter results by source. Press A to play a local song, download through MP3Juices or Openverse, or stream an Apple preview. Press X on a local song or catalog entry to add it to a playlist. Files copied to the SD card’s MUSIC folder play offline. Start plays or pauses. L1 and R1 switch tabs.
- Offline Tools includes a world atlas, WordNet dictionary, calculator, periodic table, stopwatch, timer, world clock and local pages. Put your own saved HTML or text pages in `MUOS/offline-pages`.
- YouTube opens to a controller-friendly video list. Y opens search, Up/Down moves through results, and A opens a video.
- Press D-pad Up and X together to save a screenshot. Open Photos to browse captures on the SD card.

## Sources

- [MustardOS 2606.0 Andromeda](https://muos.dev/release/current/2606_0) and the [RG35XX Pro image](https://muos.dev/installation/torrents)
- [MustardOS frontend source at the build revision](https://github.com/MustardOS/frontend/tree/876f00d5499a2f6a5e76e52c2b711b478980feb2)
- [Epic Cody RG351V theme at the source revision](https://github.com/CodyV59/es-theme-epic-cody-RG351V/tree/b810e33851f2df0f86e9e2570cddab3a40961f8f). Its assets retain their original attribution and CC BY-NC-SA 4.0 terms.
- [PortMaster Balatro](https://github.com/PortsMaster/PortMaster-New/blob/main/ports/balatro/README.md)
- [OpenCloud for muOS 0.1.5](https://github.com/sebastianmiletic/opencloud/releases/tag/muos-v0.1.5)
- [Openverse audio API](https://api.openverse.org/v1/) and [Jamendo](https://www.jamendo.com/)
- [Libretro gameplay previews](https://github.com/libretro-thumbnails), with image URLs in `source/explorer/preview-attributions.txt`

## Update an existing WaveOS card

Build the launcher using `source/build-launcher.sh FRONTEND_CHECKOUT` at the MustardOS revision listed above. Build the patched terminal with `source/build-terminal.sh FRONTEND_CHECKOUT ARM64_LIB_DIRECTORY` using the matching MustardOS and SDL shared libraries. Run `python3 source/stage-sourapple.py STAGING_DIRECTORY` with Pillow installed and archive its contents as `SourAppleOS-update.tar.gz`. Run `./update-handheld.sh root@HANDHELD_IP` from this directory. The staged update backs up each file it replaces and leaves the game library, saves, and Home layout on the card. It migrates the old `mugar` directory to `sourapple` and updates existing launcher paths.

## Current build notes

The installed app and game launchers share the double-Home panel on the handheld framebuffer. Balatro retains its own Mods tab. Home, Explore and system settings use one quick-controls page. In games and apps, L1/R1 switch between controls and session actions, and B resumes. The shared panel requires the 640 × 480 32-bit handheld display. Volume, brightness, low power and music are on the first page. For supported Pickles games, the Game tab offers Quick save, Quick load when a quicksave exists, and Return Home through Pickles' normal exit and autosave handling. The Pickles Game tab can also hand off to its native numbered slots and autosave settings. A single Home tap exits active Pickles gameplay after the double-tap window. Other games use their own save system. DraStic defaults to a single full-size screen. Press R2 to switch screens when a DS title needs the touch display.

In Configuration → Connectivity → Wi-Fi Network, scan and select detnsw to enter a username and password in the native Wi-Fi profile. The bundle uses PEAP/MSCHAPv2 and trusts the NSW Department of Education certificate only for the `detnsw.win` domain. The root-only credential file is kept on the Linux partition.

Game wallpapers use official artwork from [Balatro](https://www.playbalatro.com/press-kit/), [Pokémon Sword and Shield](https://play.nintendo.com/media/wallpapers/pokemon-sword-shield-wallpaper-download/) and [Sonic Frontiers](https://asia.sega.com/SonicFrontiers/en/wallpaper/), and [Star Wars Battlefront II (Classic)](https://store.steampowered.com/app/6060/). Press Select in Explore to switch between consoles and franchises. The franchise view groups games across consoles without moving ROMs.

The gallery includes original animated PSP-style ribbons, a drifting star field, dithered scenes, phosphor terminal designs and generated JDM imagery. Racing wallpapers reuse gameplay previews from Explore for Initial D: Street Stage, Burnout Legends, R4: Ridge Racer Type 4, F1 2009 and Asphalt: Urban GT 2.

The supplied Apple artwork is in `assets/sourapple.jpg`. Home shows the pixel logo and the bootloader uses the matching full-screen artwork. The update uses the cropped logo as the DVD sprite. Double-tap Power to start it. A single Power tap goes through muOS suspend after the 420 ms gesture window. Each wall bounce has a 5% chance to aim the next pass toward a corner.

OpenCloud for muOS 0.1.5 is bundled as a package and launches from its Home tile. Saved account activity uses OpenCloud’s own device sign-in. The restore script uses the device's FFmpeg for streaming. GitHub is the official CLI in a terminal launcher and needs its own sign-in. The YouTube tile opens the mobile site through the existing browser runtime. When that runtime is unavailable, the terminal launcher can search for public streams with yt-dlp.

Icarus opens to USB diagnostics for an ESP32 DevKit V1 connected through its CP2102 bridge. Use Left/Right or L1/R1 to browse the square tiles, Up/Down to move inside a page, and A to open a tile, action or observation. Recon offers combined and individual Wi-Fi and BLE discovery. Wi-Fi and Bluetooth display observations and selectable details. In Console, A opens the command picker and A sends the selected command. Y opens Help and X exports the transcript. See the [Icarus hardware tests](docs/icarus-usb-audit.md) and [v1.21.1 TFT mapping](docs/icarus-tft-audit.md).

The [standalone Linux port notes](docs/standalone-linux.md) track the work required for a flashable SourAppleOS image with its own boot and userspace.

The Balatro overlay includes the Quick controls and Game tabs, opened with two Home presses. The Mods screen stages changes and shows Restart Balatro when the selection changes. Steamodded and the ARM64 Lovely loader were tested in the actual PortMaster game. Compatibility fixes for the small-screen HUD apply when Balatro starts. The retired Multiplayer add-on is disabled because its Balatro Mod Manager package aborts at startup. The current online mod requires Steam sign-in. [Official Multiplayer installation guide](https://balatromp.com/download)

The ARM64 Lovely library is in `packages/liblovely-waveos-aarch64.so`. After restoring the theme and installing and launching PortMaster Balatro for the first time, copy the library to the device and run `sh /mnt/mmc/MUOS/theme/sourapple/explorer/balatro/enable-loader.sh /path/to/liblovely-waveos-aarch64.so`.

The GTA III package contains the PortMaster wrapper. It needs data from the original PC release of GTA III. The official image, overlay and packages have SHA-256 entries in `SHA256SUMS`.

The verified transfer receipt is in `rom-import-receipt.tsv`. An archive appears there only after its ROM contents pass the handheld checksum check.

The local wallpaper build accepts JPGs in `packages/web-wallpapers` and fitted PNGs in `packages/extra-wallpapers`. The December update includes official [Balatro press art](https://www.playbalatro.com/press-kit/), [Toyota GR Yaris photos by Lee Brimble](https://media.toyota.co.uk/images/gr-yaris-exterior-static-2024-current/) and community photos of the [Lamborghini Countach](https://commons.wikimedia.org/wiki/File:1988_Lamborghini_Countach_25th_Anniversario_(51556).jpg), [Porsche 911 GT3](https://commons.wikimedia.org/wiki/File:2014_Porsche_911_GT3_(57940).jpg) and [Nissan GT-R and Skyline R33 by crash71100](https://commons.wikimedia.org/wiki/File:Nissan_GT-R_%26_Nissan_Skyline_GT-R_R33.jpg). Source pages contain the attribution and reuse terms.
