<img src="assets/sourapple-mark.png" alt="SourApple pixel logo" width="76">

# sourappleOS for RG35XX Pro

sourappleOS is a handheld Linux distribution for the RG35XX Pro built on MustardOS 2606.0 Andromeda, build `db2a3bd0`. It uses the MustardOS kernel, drivers and emulators with the SourApple launcher, controls and apps.

## Build a fresh-card image

The image builder checks the official RG35XX Pro download against the pinned checksum, embeds the application payload in an ext4 root partition, verifies the root partition and writes one compressed disk image. Install Python with Pillow and e2fsprogs before building. Run from this repository with the local packages used by the existing update build.

```sh
python3 source/build-sourapple-image.py \
  base/MustardOS_RG35XX-PRO_2606.0_ANDROMEDA-db2a3bd0.img.gz \
  SourAppleOS-RG35XX-PRO.img.gz
shasum -a 256 -c SourAppleOS-RG35XX-PRO.img.gz.sha256
```

Flash the result to a spare card and let the first boot finish expanding storage and installing the embedded apps. It selects the SourApple theme and starts audio services asynchronously on later boots. It includes SourApple Music, Photos, Offline Tools, Icarus, OpenCloud, YouTube, GitHub, Mustard Terminal, rgterm and SimpleTerminal. Your existing card's ROMs, music, saves, credentials and personal wallpaper imports are separate. The original MustardOS frontend is available as a fallback if first-boot provisioning fails.

## On the handheld

<img src="docs/screenshots/home.png" alt="SourApple Home with Moonrise wallpaper" width="320"> <img src="docs/screenshots/explore.png" alt="PSP console page in Explore" width="320">

<img src="docs/screenshots/music.png" alt="SourApple Music on RG35XX Pro" width="320"> <img src="docs/screenshots/music-search.png" alt="Controller keyboard in SourApple Music" width="320">

<img src="docs/screenshots/icarus-connected.png" alt="Icarus dashboard connected to a CP2102 USB bridge" width="320"> <img src="docs/screenshots/wallpaper-gallery.png" alt="JDM collection in the wallpaper gallery" width="320">

## System identity

SourAppleOS is a Linux distribution derived from MustardOS for the RG35XX Pro. From v1.2.1 it reports its own name, version and distribution ID in `/etc/os-release`, retains the original compatibility build and identifies its upstream base as `muos`. It currently uses the upstream board kernel, drivers, frontend runtime and system services. The independent Linux port requires a separate bootable implementation and hardware validation.

## Automatic updates

On RG35XX Pro systems using the `db2a3bd0` base build, the updater checks when Wi-Fi becomes connected and every six hours while connected. After unlocking, Home displays a centered confirmation for each newly available release once per boot, with Later and Update now. The same compact dialog displays download and verification status, then offers a restart to install. Open Settings → Updates to check manually, see the installed version, download and verify an update, and restart to install. The updater leaves games, saves, personal settings and credentials on the device. Replaced files are backed up under `MUOS/development`.

Publish a public GitHub release containing `SourAppleOS-update.tar.gz` and `SourAppleOS-update.tar.gz.sha256`. Use a release tag such as `rg35xx-pro-db2a3bd0-v1.2.0`; the updater requires the exact supported board and base build. Use `python3 source/stage-sourapple.py STAGING_DIRECTORY --public-release` to stage a distribution without local wallpaper extras or the separately supplied VPN executable. An updated base firmware or disk partition layout still requires a new image.

Devices with the earlier automatic updater can receive v1.2.0 as a bootstrap update when they next connect and restart. Subsequent updates require approval in the new update screen. Devices without the updater need the initial overlay installed once.

## Restore with the separate MustardOS image and update archive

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
- In Quick controls, open Wi-Fi and choose **Disconnect Wi-Fi** to keep Bluetooth available while offline. Open Bluetooth in the same panel and choose your paired headphones. Offline audio uses songs stored on the SD card.
- While browsing consoles or games, Y opens the Search keyboard immediately or closes Search. Start switches between typing and results.
- Use Left/Right or L1/R1 to browse Home tiles. Press A to open the selected tile. Use the paintbrush to edit Home. A picks up or places a tile and Left or Right moves it. Up selects a header region. A toggles icons and B closes the list. Each region can show up to four items. Down reaches Wallpaper, Tile style, Font style and Font size. In the wallpaper gallery, L1/R1 switch collections, Y previews full-screen, A applies a selection to the editor, and X imports personal PNG, JPEG or WebP images from `MUOS/wallpapers`. Press Start in the editor to save.
- In Mustard Terminal, type `codex` to open the native Codex interface. With the keyboard closed, press X to open the slash command palette, use the D-pad to highlight a command, and press A or Start to run it. B closes the picker. Select toggles the keyboard and Start submits a prompt. Use `/exit` to return to the shell or `codex --line` for the line interface. The handheld launcher defaults to Bash, full filesystem access, and no command approval prompts.
- Wave Terminal is listed under Applications and includes an OpenSSH client. `wave connect user@host` opens an SSH session. The future VM connection can also use a `wave-vm` alias in `/mnt/mmc/MUOS/development/wave-terminal/ssh.conf`.

- On Applications, press X on an app to pin it to Home. In Favourites, press Start on a game. To remove an optional tile, select it in Customize and press X.
- SourApple Music searches locally saved files, MP3Juices, Openverse and Apple’s music catalog. In Download, press Y to filter results by source. Press A to play a local song, download through MP3Juices or Openverse, or stream an Apple preview. Press X on a local song or catalog entry to add it to a playlist. Files copied to the SD card’s MUSIC folder play offline. Start plays or pauses. L1 and R1 switch tabs.
- Offline Tools includes a world atlas, WordNet dictionary, calculator, periodic table, stopwatch, timer, world clock and local pages. Put your own saved HTML or text pages in `MUOS/offline-pages`.
- **Lock Screen** in Applications lets you set or change a four- or six-digit PIN. Enter it as a sequence of D-pad directions. Up is 1, Right is 2, Down is 3, and Left is 4. X erases the last entry. The lock appears on boot, frontend restart, and wake from sleep or the screensaver. The PIN protects access from the controller. The files on the SD card remain readable from a computer.
- **File Explorer** opens SD folders and shows file details and short text previews. L1/R1 switches between Files and Storage, Y toggles hidden entries, and Start refreshes the list.
- **Clamidia** opens from Home or Applications. Choose **Start Treatment** to connect and **Check for Symptoms** to test the IPv4 tunnel route and HTTPS. The update build takes the supplied helper from `packages/chondria-arm64.tar.gz` and the ARM64 Debian iproute2 files from `packages/clamidia-iproute`. The license is provisioned separately over standard input and stored in a root-only file on the Linux partition. [Debian ARM64 iproute2](https://packages.debian.org/bookworm/arm64/iproute2)
- The **VPN** tab in Quick Controls lets you connect, disconnect, or check the Chondria route without leaving the current screen. Use L1/R1 to reach it. On the RG35XX Pro, the Wi-Fi monitor uses the local link state and restores the selected profile on wake when the existing reconnect-on-wake setting is on.
- Typing `codex` in Mustard Terminal opens the controller-friendly input prompt immediately. Type `/tui` for the full-screen interface. Commands with arguments, such as `codex login`, use the installed CLI directly.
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

Icarus opens to USB diagnostics for an ESP32 DevKit V1 connected through its CP2102 bridge. Use Left/Right or L1/R1 to browse the square tiles, Up/Down to browse actions inside a tile, and A to select. Wi-Fi opens Sniffers, Scanners, Attacks and General. Scanners includes combined Wi-Fi and BLE discovery, and results open in a selectable list. General includes receiver-channel controls and the firmware AP and saved SSID lists. Bluetooth includes the BLE inventory, and both radio pages have a Stop Scan button, sorting, and selectable observations. Device includes firmware information, USB refresh, the SD directory listing, and read-only backup status. GPS buttons show the hardware required for each command. In Console, A opens the diagnostic command picker, X opens the keyboard, and Y opens Help. Help lists unavailable commands as well as the supported forms. See the [Icarus hardware tests](docs/icarus-usb-audit.md) and [v1.21.1 TFT mapping](docs/icarus-tft-audit.md).

The [standalone Linux port notes](docs/standalone-linux.md) track the work required for a flashable SourAppleOS image with its own boot and userspace.

The Balatro overlay includes the Quick controls and Game tabs, opened with two Home presses. The Mods screen stages changes and shows Restart Balatro when the selection changes. Steamodded and the ARM64 Lovely loader were tested in the actual PortMaster game. Compatibility fixes for the small-screen HUD apply when Balatro starts. The retired Multiplayer add-on is disabled because its Balatro Mod Manager package aborts at startup. The current online mod requires Steam sign-in. [Official Multiplayer installation guide](https://balatromp.com/download)

The ARM64 Lovely library is in `packages/liblovely-waveos-aarch64.so`. After restoring the theme and installing and launching PortMaster Balatro for the first time, copy the library to the device and run `sh /mnt/mmc/MUOS/theme/sourapple/explorer/balatro/enable-loader.sh /path/to/liblovely-waveos-aarch64.so`.

The GTA III package contains the PortMaster wrapper. It needs data from the original PC release of GTA III. The official image, overlay and packages have SHA-256 entries in `SHA256SUMS`.

The verified transfer receipt is in `rom-import-receipt.tsv`. An archive appears there only after its ROM contents pass the handheld checksum check.

The local wallpaper build accepts JPGs in `packages/web-wallpapers` and fitted PNGs in `packages/extra-wallpapers`. The December update includes official [Balatro press art](https://www.playbalatro.com/press-kit/), [Toyota GR Yaris photos by Lee Brimble](https://media.toyota.co.uk/images/gr-yaris-exterior-static-2024-current/) and community photos of the [Lamborghini Countach](https://commons.wikimedia.org/wiki/File:1988_Lamborghini_Countach_25th_Anniversario_(51556).jpg), [Porsche 911 GT3](https://commons.wikimedia.org/wiki/File:2014_Porsche_911_GT3_(57940).jpg) and [Nissan GT-R and Skyline R33 by crash71100](https://commons.wikimedia.org/wiki/File:Nissan_GT-R_%26_Nissan_Skyline_GT-R_R33.jpg). Source pages contain the attribution and reuse terms.
