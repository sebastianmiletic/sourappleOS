# Icarus USB diagnostics audit

## Existing application

The SourAppleOS Home tile and Applications entry both launch the existing `mugar-sharky` action. The muOS shell launcher runs `browse.py sharky` through the existing app panel wrapper. The `Sharky` class in `source/explorer/sharky.py` owns Icarus navigation and drawing. It uses `display.py`, a Python standard-library `ctypes` wrapper for SDL2, SDL_ttf, and SDL_image. The browser loop already maps the D-pad, A, B, Start, and Select. It redraws on input and while a screen needs animation or refresh. This gives the diagnostic screens a launch path, renderer, and physical-button event loop to reuse.

The existing Icarus process ran as root and used about 54 MiB RSS at its menu. This is a baseline for Icarus alone. The controller target is below 100 MiB peak RSS on the handheld.

## Findings from the RG35XX Pro

| Check | Result |
| --- | --- |
| USB host | The running muOS 4.9.170 kernel enumerated the attached Silicon Labs CP2102 USB-to-UART bridge at VID/PID `10c4:ea60`. USB authorization was enabled. |
| Interface | Interface 0 exposed one 64-byte bulk input endpoint and one 64-byte bulk output endpoint. |
| Kernel serial support | `CONFIG_USB_SERIAL` and `CONFIG_USB_ACM` are disabled. The interface has no bound driver and the system exposed neither a `ttyUSB` nor a `ttyACM` device for it. |
| Userspace access | The handheld's installed `libusb` 1.0.26 opened the bridge, claimed interface 0, and released it successfully. The library reports hotplug support. |
| Board identity and power | The USB identifier names the bridge. The bridge advertises 100 mA in its USB descriptor. Sustained board power during operation has yet to be measured. |

USB host role is already working with the current cable and connection. The first implementation can use the app's current runtime permission to access only the selected bridge. A kernel rebuild or USB-role change is unnecessary for this transport. Silicon Labs documents direct userspace control and bulk transfers for this interface. [Silicon Labs CP210x interface specification](https://www.silabs.com/documents/public/application-notes/AN571.pdf) · [libusb device handling](https://libusb.sourceforge.io/api-1.0/group__libusb__dev.html)

## Implementation sequence

1. **Transport.** Add a separate Python transport module using the installed `libusb` through `ctypes`. Match the selected bridge using VID/PID and the USB path or serial descriptor when available. Read endpoint addresses from the attached interface. Keep one lightweight worker for USB transfers and use hotplug to discover attach and detach. Use bounded timeouts and surface separate status for missing device, busy interface, and I/O timeout. Preserve the user's baud-rate setting across reconnects, with 115200 as the documented default. Avoid toggling reset or bootloader lines. If a future image exposes an actual serial TTY for a supported bridge, use a standard-library `termios` backend behind the same interface. [Marauder serial documentation](https://github.com/justcallmekoko/ESP32Marauder/wiki/CLI)
2. **Protocol and verification.** Send the documented `info` request as the first UART test. Verify the reply on the connected board before parsing version, hardware name, and available radio fields. If it fails, check the same board on a known-good host serial connection to distinguish a firmware or UART configuration problem from the handheld transport. Use the firmware capability response to intersect with a fixed list of approved diagnostic actions. Keep at most one request in flight, disable repeated confirmation while it is pending, and keep receive buffers bounded. A timeout or unplug invalidates the request. After reconnect, rerun identification only and return to idle. [Marauder device information](https://github.com/justcallmekoko/ESP32Marauder/wiki/Info)
3. **Diagnostics.** Make passive inventory available only after the attached build is confirmed to support beacon-only reception and stopping it reliably. Display bounded access point summaries with SSID, channel, and other metadata actually returned by the firmware. Use a fixed diagnostic action list and export local summaries with hardware identifiers redacted by default. Show power as unavailable when the board does not provide live telemetry. [Marauder beacon reception](https://github.com/justcallmekoko/ESP32Marauder/wiki/sniffbeacon)
4. **Icarus screens.** Keep the existing launcher and SDL2 renderer. Add Connection, Device, and Log screens using live state from the transport. D-pad moves focus, A confirms, B backs out, Start returns to the dashboard, and Select opens connection and export options. Refresh on state and log changes, with a fixed-size log and no persistent helper process. Keep the visual menu reachable without a connected board.
5. **Acceptance tests.** Prove the real UART request and response on this handheld. Verify cable removal during idle and during a request, reconnect without command replay, timeout recovery, and operation with another USB device present. Test each physical button, validate passive inventory against an access point you control, and measure peak RSS and unused-connection CPU use. Confirm USB power stability separately during the hardware run.

Phase 1 verified USB enumeration and userspace access. The ESP32 kept its existing firmware throughout testing.

## Live identification

The attached ESP32 DevKit V1 has an ESP-WROOM-32 module and the CP2102 bridge described above. Its existing firmware replied at 115200 baud and identified itself as Marauder v1.21.1 with the `ESP32 LDDB` firmware target. The target name comes from the flashed build.

Icarus opens directly to a D-pad dashboard inspired by [ESP32 Marauder Desktop](https://github.com/0xsys/ESP32-Marauder-Desktop). The handheld implementation reuses Python, SDL2, and the CP2102 transport. Device, Wi-Fi, Bluetooth, and Console are separate pages. A refreshes device information or starts a 12-second scan. An empty scan retries once after the firmware acknowledges the stop. A stops an active scan and B returns to the dashboard. Each radio retains a separate list for the current connection. X exports results to `MUOS/diagnostics`, with radio addresses excluded from CSV exports. Identification runs once when the bridge is detected and again after re-enumeration.

## Feature checklist

| Feature | Status | Compatibility, changes, and limitations |
| --- | --- | --- |
| USB firmware information | COMPLETE | CP2102 at 115200 baud. The installed v1.21.1 firmware returned the ESP32 LDDB target through `icarus_usb.py`. |
| Wi-Fi access-point inventory | COMPLETE | On the RG35XX Pro, the ESP32 returned seven distinct beacon records and the Icarus UI exported all seven rows. `sharky.py` and `icarus_usb.py` show SSID, BSSID, channel, and RSSI with bounded live updates. |
| BLE discovery | COMPLETE | The ESP32 detected a temporary, named BlueZ test advertisement from the handheld's built-in Bluetooth adapter. The Icarus CSV included the test device among eight BLE observations. The firmware uses active BLE discovery, which can request scan responses. |
| Wi-Fi channel summary | COMPLETE | The handheld displayed five observed APs on channel 1 and exported counts and RSSI statistics. The channel CSV counts matched the AP CSV. |
| Result export and non-blocking scans | COMPLETE | The controller stopped a Wi-Fi scan early with A and displayed the stopped state. Device text, Wi-Fi AP, channel and BLE exports were verified on the handheld. The worker allows one radio scan at a time with a 64-record limit. A physical unplug during an active scan remains to be tested. |
| USB reconnect | COMPLETE | Deauthorizing and reauthorizing the CP2102 through Linux USB sysfs changed the live UI to disconnected and back to connected with automatic identification. Icarus used about 58 MiB peak resident memory during the hardware run. |
| Wi-Fi client or probe tracking and broad frame capture | Out of scope | The handheld implementation surfaces access-point observations and BLE device discovery. |
| Beacon generation and authentication or association stress | Out of scope | The handheld command list covers identification, AP and BLE discovery, and stopping an active scan. |
| Additional bands and external radios | UNSUPPORTED | The fitted ESP-WROOM-32 has a shared 2.4 GHz radio and the specified board has no external radio or GPS module. |

Icarus uses the already flashed firmware and sends only the fixed diagnostic requests. The handheld client is built and tested independently of firmware compilation. [ESP32 radio coexistence documentation](https://docs.espressif.com/projects/esp-idf/en/latest/esp32/api-guides/coexist.html)

The Wi-Fi view can show the firmware's in-memory access-point list as a fallback. When it does, it labels the rows as cached and leaves the address column empty. The Console shows recent connection and scan activity above the redacted firmware report.

Press Y in Wi-Fi to switch between access points and channels. Channel rows contain the number of observed access points, strongest RSSI, and median RSSI. These values describe the AP inventory from the installed ESP32's 2.4 GHz radio. Channel occupancy and interference require separate measurements. X writes the visible report to `icarus-wifi.csv` or `icarus-channels.csv`. Bluetooth can also read the firmware's fixed BLE inventory list if the live stream yields zero rows.

## Upstream serial framing

Marauder v1.21.1 answers a `protocolinfo --machine` request with an `@MARAUDER:` JSON envelope. Icarus matches protocol version, request identity, command, and success status. The envelope reports the firmware version and storage protocol capabilities. The device's human-readable `info` response supplies the board name, SDK, and SD card fields. The official envelope is separate from the custom Desktop firmware's `@J` status and list formats. Icarus verifies the official handshake when available and uses the installed build's observed text replies for its scan views. [Tagged firmware source](https://github.com/justcallmekoko/ESP32Marauder/blob/v1.21.1/esp32_marauder/CommandLine.cpp)

## Console and Help

Open **Help** from the Icarus dashboard or press **Y** from Console. Use the D-pad to highlight a command. A opens that command in Console. Press A again to send it. In Console, X exports the bounded transcript to `MUOS/diagnostics/icarus-console.txt`. Device and firmware inventory console lines redact MAC addresses in the transcript.

| Help entry | Response and scope |
| --- | --- |
| `info` | Plain-text firmware, board, SDK and SD card fields. |
| `protocolinfo --machine <transaction-id>` | Protocol 1 JSON. Icarus generates and checks the transaction ID. |
| `channel` | The firmware's current channel, as a plain-text number. |
| `list -a` | The firmware's stored access-point list. It may be empty even when the live scan displays observations. |
| `list -b` | The firmware's stored BLE list. |
| `sniffbeacon` | Start bounded access-point discovery. Results appear in Wi-Fi. |
| `sniffbt` | Start bounded BLE discovery. Results appear in Bluetooth. |
| `stopscan` | Cancel discovery and wait for the firmware's stop acknowledgement. |

The Help entries are the command allowlist, with exact wire syntax for each diagnostic operation. GPS and SD workflows require hardware the tested board does not report. The controller omits attack, arbitrary packet capture and targeted tracking functions.
