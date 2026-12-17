# Icarus and Marauder v1.21.1 TFT command audit

I compared the tagged firmware's TFT menu builders and callbacks with the CLI handlers. The connected DevKit V1 identified its build as ESP32 LDDB. The tag enables Bluetooth and SD support for LDDB, leaves TFT and GPS support disabled, and the running board reported no connected SD card. The physical DevKit therefore exposes serial diagnostics. Its TFT behavior is source-verified only on the corresponding display-enabled source paths. [Firmware build flags](https://github.com/justcallmekoko/ESP32Marauder/blob/v1.21.1/esp32_marauder/configs.h#L551-L564)

## Verified TFT hierarchy

The tagged root builder inserts **Recon → WiFi → Bluetooth → GPS → Device → Reboot**. Bluetooth is compile-time gated. GPS needs both the compile-time feature and an available module. **Console and Help are host additions.** The handheld layout has seven tiles in this order: Wi-Fi, Bluetooth, GPS, Device, Console, Help, Reboot. Wi-Fi → Scanners contains the combined passive discovery action and native Recon status. Settings belongs inside Device. The root callback names below refer to TFT code paths. [TFT root and Recon callbacks](https://github.com/justcallmekoko/ESP32Marauder/blob/v1.21.1/esp32_marauder/MenuFunctions.cpp#L4999-L5070)

| Root | Tagged TFT immediate children and relevant submenus | Icarus controls |
| --- | --- | --- |
| WiFi | Sniffers, Scanners, Attacks, General. Sniffers includes Beacon Sniff, packet and channel views, and AP/station scanning. Scanners includes ping, ARP and service/IP scans. General manages Wi-Fi lists and saved Wi-Fi information. | Start/stop AP discovery, channel summary, AP list, selectable AP/channel details. |
| Bluetooth | Sniffers and Attacks. Sniffers includes generic BLE, a Bluetooth analyzer and specialized advertisement views. | Start/stop generic BLE discovery, inventory, selectable observations. |
| GPS | GPS Data, NMEA Stream, GPS Tracker and GPS POI. The POI submenu includes Mark POI. | Hardware status and requirement details. Live GPS controls are unavailable on LDDB. |
| Recon | Start WiFi and Start BLE call the native Recon subsystem. The display input loop stops it. | Wi-Fi → Scanners contains combined AP and BLE inventory and the read-only native Recon status. |
| Device | Save/Load Files, Brightness, Info, Settings and Geofences. SD availability gates firmware updates, SPIFFS backup/restore and SD File Browser. | Firmware info, read-only settings, protocol, serial baud, storage and TFT capability details. |
| Console | No corresponding TFT root entry. | Command picker, manual input for supported diagnostic forms, and serial response log. |
| Help | No corresponding TFT root entry. The CLI prints help over serial. | Command reference includes unavailable names and a live filtered firmware help query for supported diagnostics. |
| Reboot | Direct `ESP.restart()` callback. | Cancel-first confirmation and firmware identification after restart. |

[Wi-Fi and Bluetooth builders](https://github.com/justcallmekoko/ESP32Marauder/blob/v1.21.1/esp32_marauder/MenuFunctions.cpp#L5053-L5542) · [Wi-Fi General](https://github.com/justcallmekoko/ESP32Marauder/blob/v1.21.1/esp32_marauder/MenuFunctions.cpp#L3529) · [Device and GPS builders](https://github.com/justcallmekoko/ESP32Marauder/blob/v1.21.1/esp32_marauder/MenuFunctions.cpp#L5543-L5628)

## Command-to-tile mapping

Entries grouped on one row share a disposition. **Shared** means the TFT and a CLI handler use the same feature/backend or state. **Direct** means the TFT callback actually calls the CLI dispatcher. **Serial** means the exact CLI operation has no matching callback established in the audited submenu. The table covers the supplied command inventory by verb. Help in Icarus shows the installed command forms. The source links give the original argument grammar. [CLI implementation](https://github.com/justcallmekoko/ESP32Marauder/blob/v1.21.1/esp32_marauder/CommandLine.cpp)

| CLI command or variant | Feature tile | TFT relationship | Icarus / hardware |
| --- | --- | --- | --- |
| `sniffbeacon` | WiFi | Shared AP scan mode through Beacon Sniff | Implemented and tested |
| `sniffbt` with no flags | Bluetooth | Shared general BLE scan mode | Implemented and tested |
| `sniffbt` typed modes | Bluetooth | Several specialized TFT callbacks share scan modes. A one-to-one match for every argument is unverified. | Specialized identification and tracking modes excluded |
| `stopscan` | WiFi / Bluetooth / Recon | Shared stop behavior in the TFT input loop | Implemented and tested |
| `recon wifi`, `recon ble`, `recon stop` | Recon | Shared native Recon subsystem | Source-mapped. Icarus uses its bounded AP and BLE scan paths for combined discovery |
| `recon status` | Recon | Serial status reply | Read-only query implemented |
| `channel` | WiFi | Serial channel query. TFT channel graphs use separate analysis modes | Read-only query implemented and tested. Channel selection is restricted to channels 1–11 and tested on an attached board |
| `packetcount` | WiFi | Shared packet-rate scan mode | Source-mapped. Icarus channel analysis counts observed APs |
| `pingscan`, `arpscan`, `portscan` | WiFi | Shared scanner modes and IP picker. Exact CLI flags are distinct | Active network scans excluded |
| `scanall` | WiFi | Shared AP/station scan mode | Client observation excluded |
| `sniffraw`, `sniffprobe`, `sniffpwn`, `sniffpinescan`, `sniffmultissid`, `sniffdeauth`, `sniffpmkid`, `sniffsae` | WiFi | Matching or closely related radio modes in Sniffers. Exact capture flags are serial-side | Broad packet capture and handshake monitoring excluded |
| `mactrack`, `remoteid`, `csimotion` | WiFi | MAC Monitor, Remote ID views, and CSI Motion Monitor. Hardware gates and exact CLI suboperations differ | Tracking and motion-surveillance functions excluded |
| `foxhunt`, `findmy`, `sniffskim` | WiFi / Bluetooth | Target-specific TFT views. Mode-by-mode argument parity is unverified | Target-specific tracking and classification excluded |
| `evilportal`, `karma`, `attack` | WiFi | Related TFT functionality exists; exact CLI dispatch is not established for all arguments | Excluded |
| `blespam`, `spoofat` | Bluetooth | Related TFT functions exist; exact CLI dispatch is not established | Excluded |
| `randapmac`, `randstamac`, `cloneapmac`, `clonestamac` | WiFi | General MAC-management features share underlying state; exact command wiring is unverified | Address impersonation excluded |
| `list -a`, `list -b` | WiFi / Bluetooth | TFT has corresponding data structures and pickers. The text serialization is serial-side | Implemented and tested |
| `list -s/-c/-t/-i/-p/-f/-x/-m`, `select`, `clearlist`, `ssid`, `add`, `join` | WiFi / Bluetooth | List, selection, inventory and saved-network counterparts exist. Parity for each list flag and exact CLI filter is unverified | Not in the handheld allowlist. Results can be opened locally without changing firmware lists or joining networks |
| `gpsdata`, `gps`, `nmea`, `gpspoi`, `gpstracker` | GPS | TFT GPS feature counterparts exist on GPS-enabled builds. Detailed CLI flags and constellation selection are serial-side or unverified | Unavailable on LDDB |
| `geofence` | Device / GPS | TFT Geofences is under Device, with an editor and slots. Exact serial syntax differs | Requires GPS support for live use; edits not exposed |
| `info` | Device | Shared `RunInfo()`; per-AP CLI arguments are distinct from the root info screen | Bare query implemented and tested. Icarus AP details use observed fields |
| `settings` | Device | Shared settings model. TFT rows toggle values directly | Read-only query implemented. Persistent writes and resets not exposed |
| `protocolinfo` | Console / Device | Serial machine capability negotiation | Implemented and tested with matching transaction |
| `led` | Device | No dedicated TFT LED callback verified in Device root | CLI command source-mapped; external or board LED operation unverified |
| `brightness` | Device | TFT brightness callback. The CLI exposes its own cycle/level arguments | TFT unavailable on this build |
| `update`, `ls`, `save`, `load`, `upload` | Device | TFT update/browser/file or conditional upload counterparts. Exact serial path and upload flags differ | No SD present. Direct upload is disabled by the LDDB build |
| `backupspiffs`, `restorespiffs` | Device | **Direct** dispatch from the TFT backup and restore callbacks | No SD present; no storage writes performed |
| `backupstatus`, `sdstream` | Device / Console | Serial status and framed file transfer. No dedicated TFT callback found | No SD present; unverified on this hardware |
| `help` | Help | Serial CLI help dispatch | Filtered diagnostic inventory implemented |
| `reboot` | Reboot | Shared `ESP.restart()` entry point, called directly by TFT | Confirmed action in Icarus |

## Discrepancies and safe additions

- Native Recon starts one radio mode at a time and can expose richer observations. Icarus combines only the two bounded inventories. The native status query is separate from the Icarus scan indicator.
- TFT Channel Analyzer and Channel Summary use separate graph modes. Icarus reports observed AP counts and RSSI per channel from actual beacon/list data.
- Console, filtered firmware Help, protocol negotiation, SD root listing, and read-only SPIFFS backup status use serial commands. Reported storage errors are displayed in Console.
- Exact CLI modifiers without a confirmed TFT analogue are marked serial-side or unverified above. No firmware was changed.

The verified serial-only surfaces are protocol negotiation, printed help, the native Recon status reply, the plain-text AP and BLE inventory replies, and SD status/streaming. TFT lists can use the same inventory records independently. TFT support for the exact LED arguments, channel-setting arguments and specialized mode modifiers remains unverified. GPS, TFT brightness and direct upload are unavailable in the LDDB build. SD-dependent workflows need a card.

## Live handheld verification

During testing of an earlier build, the Icarus Recon tile exported six Wi-Fi APs and eleven BLE observations, including a temporary named test advertisement. On the handheld, I verified selection and AP details, the GPS hardware status, read-only settings, and the reboot confirmation followed by firmware re-identification. The connected board returned one current-channel row, one native Recon status row, 44 settings output rows and 11 filtered help entries. The test advertisement was stopped afterward.
