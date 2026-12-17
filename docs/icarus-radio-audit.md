# Icarus radio menu audit

## Baseline before this update

The seven-tile Home menu was unchanged. The relevant paths were `sharky.py` for navigation, `icarus_usb.py` for CP2102 transactions and observation parsing, and `controller_text.py` for manual input. No separate ESP32 firmware is built by this project. The attached board identified itself as ESP32 LDDB running Marauder v1.21.1. Its command dispatcher, radio implementations, and on-device responses were compared with the handheld code. [Firmware command dispatcher](https://github.com/justcallmekoko/ESP32Marauder/blob/v1.21.1/esp32_marauder/CommandLine.cpp) · [Firmware radio implementation](https://github.com/justcallmekoko/ESP32Marauder/blob/v1.21.1/esp32_marauder/WiFiScan.cpp)

| Menu or action | Baseline audit |
| --- | --- |
| WiFi → Sniffers → Start Wi-Fi discovery | Sends `sniffbeacon`, parses beacon summaries, and sends `stopscan`. Some rejected requests still opened a results page because the button used a separate fire-and-forget method. |
| WiFi → Sniffers → Wi-Fi results; Scanners → Wi-Fi results | Opens the latest local result set. Firmware AP inventory was only a fallback when no live beacon rows parsed. |
| WiFi → Sniffers → Channel activity and Results → Channel analysis | Shows real observation counts, strongest RSSI, and median RSSI per channel. No serial command is required for the aggregation. |
| WiFi → Sniffers → `packetcount` | Informational row. Native packet rates are emitted for selected APs or stations. This app does not run a selected-target packet collection session. |
| WiFi → Sniffers → `sniffprobe`, `sniffdeauth`, `sniffraw`, `sniffpmkid`, `sniffsae`, `sniffpwn`, `sniffpinescan`, `sniffmultissid`, `remoteid` | Informational rows for capture, handshake monitoring, or tracking modes. Raw directed probes and tracking commands remain outside the executable interface. |
| WiFi → Scanners → Start Wi-Fi discovery, Combined discovery, Firmware Recon status | Starts the same bounded beacon scan, sequences the bounded WiFi and BLE scans, or executes the read-only `recon status` query. Native `recon` start modes remain unavailable. |
| WiFi → Scanners → `pingscan`, `arpscan`, `portscan`, `scanall`, `mactrack` | Informational rows. Active probing and station tracking are unavailable. |
| WiFi → Attacks → `attack`, `evilportal`, `karma`, `ssid`, `join`, `randapmac`, `randstamac`, `cloneapmac`, `clonestamac` | Names were visible, with a generic disabled label. No serial handlers for these commands. CLI support does not mean the handheld enables them. |
| WiFi → General → Current receiver channel, Set receiver channel, Saved SSIDs, Firmware information | Connected to `channel`, the bounded `channel -s` selector, `list -s`, and `info`. No wrong arguments found in those tested forms. |
| WiFi → General → Access point inventory | Sent `list -a` to Console only. The firmware index was discarded by the fallback parser. Selecting an observation showed local RSSI and channel but never queried its firmware AP details. |
| WiFi → General → `select`, `add`, `clearlist`, `save`, `load`, `upload` | Informational entries. The results list selects, sorts, and filters locally. No firmware inventory writes or uploads were wired. |
| Bluetooth → Sniffers → Start BLE discovery and BLE results | Sends generic `sniffbt` and uses the shared Stop handler. LDDB's live callback can omit a newline. A newline-only parser could miss updates, and once one live row parsed the job skipped cache reconciliation. |
| Bluetooth → Sniffers → BLE inventory | Sent `list -b` to Console only. It did not refresh the selectable list or display cache-specific fields in the details screen. |
| Bluetooth → Sniffers → `sniffskim`, `findmy`, `foxhunt` | Informational tracking entries. Generic BLE output contains a name or address and RSSI. The checked generic serial output does not identify a beacon subtype or expose the associated manufacturer's payload. |
| Bluetooth → Bluetooth Attacks → `blespam`, `spoofat` | Names were visible with a generic disabled label. The firmware lists them, and Icarus provides no executable controls. |
| Both radio result lists → Sort, Filter, Select, Export, Stop scan | Sort/filter/select worked on local rows. Export saved the entire scan regardless of the filter. Stop acknowledged firmware termination but the scan's safe response lines were not retained for debugging. |

The baseline serial transport already bounded reads, matched command echoes, supported transaction-matched machine frames for diagnostics, and re-identified the USB device on replacement. Scan operations are separate from request/reply commands. Firmware inventories were the missing link between Console and the selectable results screens.

## Verification of this update

| Feature | Firmware command | UI connected | Hardware tested | Status |
| --- | --- | --- | --- | --- |
| Beacon discovery and network details | `sniffbeacon`, `stopscan` | WiFi → Sniffers → Results | Yes | Three observations displayed. The board acknowledged Stop. The result details use observed SSID, channel, RSSI, and BSSID where present. |
| Probe activity | `sniffprobe`, `stopscan` | WiFi → Sniffers → Observe probe activity | Yes | Three reports in one channel bucket before cancellation. The UI retains counts only and discards addresses and requested network names. |
| Firmware AP refresh | `list -a` | WiFi → General → Access point inventory | Yes | The firmware returned an empty list in this run. The results screen displayed the real cache count. |
| Indexed AP information and aggregate station count / frame statistics | `list -a`, then `info -a <index>` | Selecting a firmware-indexed AP | Empty-list guard only | Invalid indices are rejected before transmission. The positive reply path is covered by a serial fixture. The attached board did not provide an indexed AP to query. Icarus omits the firmware's handshake-status field. |
| Channel and signal analysis | Beacon and firmware inventory replies | WiFi results → Channel analysis | Yes | Groups real AP observations by channel and shows counts plus strongest and median RSSI. It does not claim to represent total packet traffic. |
| Channel selection | `channel`, `channel -s <channel>` | WiFi → General | Verified on the same board in the preceding hardware test | Receiver adjustment for channels 1–11. |
| Generic BLE discovery and inventory refresh | `sniffbt`, `stopscan`, `list -b` | Bluetooth → Sniffers → Results and BLE inventory | Yes | Seven firmware entries displayed. Explicit refresh preserved the seven firmware indices, advertisement labels, and RSSI values. Cache and discovery sources remain distinguishable. |
| iBeacon observation | Firmware iBeacon mode of `sniffbt`, `stopscan` | Bluetooth → Sniffers → Observe iBeacons | Start and Stop confirmed | The firmware acknowledged iBeacon mode and cancellation through Icarus. No iBeacon advertisements were observed during the trial. A fixture checks that stale rows arriving before mode confirmation are discarded. |
| Network selection, sorting, filtering, and export | Host actions on firmware observations | Both Results menus | Yes for WiFi | Filtered export contained two of the three actual observations. Filtered export applies to both radio views and omits device addresses. |
| Wireless reconnaissance | `sniffbeacon`, `sniffbt`, `stopscan`; native query `recon status` | WiFi → Scanners and Bluetooth → Sniffers | Individual radio paths hardware-tested | The app combines two bounded observation modes. It does not invoke native Recon start modes. |
| Attack and specialized tracking entries | Names listed in the baseline audit | Informational only | All eleven attack menu names observed in live `help` output. Execution was excluded. | No disruptive commands, credential collection, impersonation, wireless flooding, targeted tracking, or CSI motion monitoring were enabled. |
| Native packet-rate and station inventory | `packetcount`, `list -c`, `scanall` | Informational only | Not run | The native packet-rate mode depends on selected APs or stations. Individual station inventory and targeted packet collection remain unavailable. |

The console retains recognized beacon and BLE summary lines and firmware start/stop messages for debugging. Probe rows are deliberately excluded from the serial transcript. Marauder's generic BLE scanner uses ordinary BLE scan requests, so this is device discovery rather than receive-only RF monitoring.

The automated suite passed 58 tests, covering radio navigation and rejection, parser and cancellation behavior, filtered exports, and USB removal and reconnection fixtures. Hardware verification exercised Icarus handlers against the USB-connected board on the RG35XX Pro. The test harness sent controller events to the handlers and did not require physical button presses.
