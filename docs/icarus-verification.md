# Icarus firmware verification

The handheld identified an ESP32 DevKit V1 over CP2102 at 115200 baud. The firmware identified itself as Marauder v1.21.1, ESP32 LDDB, ESP-IDF v5.5.1-710-g8410210c9a. It reported **SD Card: Not Connected**. The [TFT and CLI source audit](icarus-tft-audit.md) distinguishes shared firmware functions from direct CLI calls.

Icarus keeps seven tiles in this order: WiFi, Bluetooth, GPS, Device, Console, Help, and Reboot. WiFi → Scanners contains Icarus's sequential passive discovery and the firmware's `recon status` query. The two radio discovery modes have individual buttons and result lists.

## Hardware results

| Command sent | Expected reply | Attached board result | Icarus surface |
| --- | --- | --- | --- |
| `info` | Board and firmware information | 11 lines, including version and hardware | Device → Device Information |
| `channel` | Current channel | One numeric line | WiFi → General |
| `channel -s 1` | Receiver channel | The firmware echoed channel 1 after setting it to its existing value | WiFi → General |
| `list -a` | AP inventory | One line at the time of the test | WiFi → General |
| `list -b` | BLE inventory | Eight lines at the time of the test | Bluetooth → Sniffers |
| `list -s` | Saved SSIDs | One line at the time of the test | WiFi → General |
| `sniffbeacon`, then `stopscan` | Passive AP observations followed by a stop acknowledgement | Three AP observations in the four-second cancellation test. The firmware confirmed the stop. | WiFi → Sniffers → Results |
| `sniffbt`, then `stopscan` | BLE observations followed by a stop acknowledgement | No BLE results in the four-second window. The firmware confirmed the stop. The separate inventory read returned eight lines. | Bluetooth → Sniffers → Results |
| `stopscan` | Firmware acknowledgement | Returned `Stopping WiFi tran/recv` | Console, or Stop Scan in the results list |
| `recon status` | Native Recon state | One line returned | WiFi → Scanners |
| `protocolinfo --machine qa-check` | Transaction-matched protocol and firmware frame | Protocol 1, success, v1.21.1, storage capabilities advertised | Device → Device Information or Console |
| `settings` | Current settings | 44 displayed lines | Device → Device Management |
| `ls /` | SD root listing if mounted | No directory entries returned with the SD card absent | Device → Storage and Files |
| `backupstatus` | Backup status or storage error | Text response reported `SD_NOT_READY` | Device → Storage and Files |
| `backupstatus --machine qa-backup` | Transaction-matched storage status or error | Matched `qa-backup`, returned `SD_NOT_READY`, and retained the frame in the console | Device → Storage and Files or Console |
| `sdstream /diagnostics/icarus-check.txt` | SD stream or storage error | First received `BUSY` after firmware identification. After an explicit `stopscan`, received `SD_NOT_READY`. Both error frames remained visible. | Device → Storage and Files or Console |
| `help` | Firmware help | 14 safe diagnostic lines were shown. Exact firmware syntax is retained for applicable safe commands. | Help → Firmware Help |

For passive scans, Icarus displays parsed observations and the scan outcome. The ordinary console keeps response line boundaries, leading whitespace, and matched machine frames. Terminal control sequences are stripped, and settings output retains sensitive-field redaction. The console keeps a bounded transcript and up to 32 distinct consecutive command entries for the current session. L1 and R1 recall command history in the keyboard. Firmware help is scoped to diagnostic forms. The Help inventory also names restricted and unavailable commands.

SD text preview supports regular text, CSV, and JSON files in the ESP32 card's `/diagnostics/` directory, up to 32 KiB. It validates the base64 frames, byte count, and CRC-32. Successful transfers and malformed transfers were tested with serial fixtures. The attached board could only exercise the error path because no SD card was mounted. The firmware's synchronous text stream does not support interruption with `stopscan`; leaving the app cancels the host read.

## Remaining commands and limits

| Area | Command inventory | Disposition |
| --- | --- | --- |
| WiFi / Sniffers | `packetcount` | Native packet-rate mode is not integrated. The channel view counts observed APs without packet capture. |
| WiFi / Sniffers | `sniffprobe`, `sniffraw`, `sniffdeauth`, `sniffpmkid`, `sniffsae`, `sniffpwn`, `sniffpinescan`, `sniffmultissid`, `remoteid` | Broad capture, handshake monitoring, and tracking remain outside the executable interface. |
| WiFi / Scanners | `pingscan`, `arpscan`, `portscan`, `scanall`, `mactrack` | Active network probing and station tracking are not integrated. Station list variants are also unavailable. |
| WiFi / Attacks | `attack`, `evilportal`, `karma`, `ssid`, `join`, `randapmac`, `randstamac`, `cloneapmac`, `clonestamac` | Names are indexed in Help. Icarus exposes no attack, impersonation, credential, or provisioning controls for these commands. |
| WiFi / General | `list`, `info`, `select`, `add`, `clearlist`, `save`, `load`, `upload` | The AP, BLE, and saved SSID list variants plus bare `info` are verified. Per-index firmware information and inventory mutations were not implemented. Results can be selected, filtered, sorted, and exported locally. Direct upload is unavailable on the LDDB build. |
| Bluetooth / Sniffers | `sniffskim`, `findmy`, `foxhunt`, targeted variants of `sniffbt` | Targeted identification and tracking are restricted. Generic BLE discovery is available. |
| Bluetooth / Attacks | `blespam`, `spoofat` | Indexed by name. Transmission and impersonation are disabled. |
| GPS | `gpsdata`, `gps`, `nmea`, `gpspoi`, `gpstracker`, `geofence` | The installed board build has no GPS support. The tile shows the requirement. |
| Device / Management | `settings`, `brightness`, `update`, `led` | The settings query works. Settings writes, firmware updates, and LED controls were not implemented. TFT brightness requires a display-enabled build. |
| Device / Storage | `backupspiffs`, `restorespiffs` | The firmware advertises these operations. Writing or restoring SPIFFS was not implemented in Icarus and was not tested on an unmounted card. |
| Console only | `csimotion` | Source-mapped, unavailable for execution. |
| Device and Reboot | `reboot` | Confirmation invokes the firmware reboot command. The console routes users to confirmation. |
| WiFi / Scanners | `recon wifi`, `recon ble`, `recon stop` | The shipped combined action uses bounded AP and BLE discovery and the app's cancellation path. Native Recon start modes do not run from Icarus. |

The automated suite verifies command validation, malformed frames and transaction matching, scan cancellation, disconnect and reconnect through a simulated USB change, menu state, command history, snapshot contents, and SD stream framing. The live verification left GPS operation and successful SD transfers unverified because the necessary hardware was absent.

The UI was also driven through a full WiFi discovery, which produced three real AP observations and a JSON snapshot with the same three records. The Bluetooth results screen displayed four entries from the firmware cache after the bounded scan. Reboot was tested through the confirmation screen, and Icarus identified the same firmware again after the board restarted.
