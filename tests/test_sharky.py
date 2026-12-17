from pathlib import Path
import base64
import json
import sys
import tempfile
import unittest
import zlib
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source/explorer"))
import sharky
from icarus_usb import (DiagnosticState, Diagnostics, JOIN_SAVED_WIFI, Observation, ScanResult, UsbError,
                        cached_inventory, console_read, machine_info, observe_probes, parse_observation,
                        saved_wifi_status, scan, ssid_inventory_status, stream_sd_text)
from threading import Event
from contextlib import nullcontext


class IcarusTests(unittest.TestCase):
    def setUp(self):
        replacement = patch.object(sharky, "Diagnostics")
        self.addCleanup(replacement.stop)
        self.usb = replacement.start().return_value
        self.app = sharky.Sharky(Mock())

    def test_wi_fi_action_is_fixed_to_inventory(self):
        self.usb.state = DiagnosticState()
        self.usb.execute.return_value = ""
        self.app.handle("select")
        self.app.handle("select")
        self.app.handle("down")
        self.app.handle("select")
        self.usb.execute.assert_called_once_with("sniffbeacon", continuous=True)
        self.assertEqual(self.app.panels[-1][0], "Wi-Fi results")
        self.app.handle("back")
        self.app.handle("back")
        self.app.handle("back")
        self.usb.stop_scan.assert_called_once()
        self.assertIsNone(self.app.page)

    def test_device_refresh_and_baud_controls(self):
        self.app.page = sharky.DEVICE
        self.usb.state = DiagnosticState()
        self.app.handle("native")
        self.usb.refresh.assert_called_with(step=1)

    def test_no_launch_animation(self):
        self.app.last_state = self.usb.state
        self.assertFalse(self.app.animating())

    def test_carousel_wraps_and_opens_the_focused_tile(self):
        with patch("sharky.time.monotonic", return_value=2.0):
            self.app.handle("left")
        self.assertEqual(self.app.selection, sharky.REBOOT)
        self.assertAlmostEqual(self.app.slide_position(2.0), 0)
        self.assertEqual(self.app.slide_position(3.0), sharky.REBOOT)
        self.assertIsNone(self.app.slide_started)
        self.app.handle("select")
        self.assertEqual(self.app.page, sharky.REBOOT)
        self.app.handle("back")
        self.assertEqual(self.app.selection, sharky.REBOOT)

    def test_carousel_honors_reduced_motion(self):
        self.app.reduce_motion = True
        self.app.handle("next_tab")
        self.app.draw_carousel()
        art, x, _, width, _ = self.app.screen.image.call_args.args
        self.assertEqual(art.name, "icarus-bluetooth-glyph.png")
        self.assertEqual(x + width / 2, 320)
        self.assertIsNone(self.app.slide_started)

    def test_wifi_uses_a_focused_list_with_one_connection_header(self):
        self.app.page = sharky.WIFI
        self.usb.state = DiagnosticState(fields=(("Version", "v1.21.1"),))
        self.app.handle("down")
        self.assertEqual(self.app.cursor, 1)
        self.app.draw()
        captions = [call.args[0] for call in self.app.screen.text.call_args_list]
        self.assertIn("Scanners", captions)
        self.assertEqual(captions.count("ESP-32 connected"), 1)
        self.app.screen.rounded.assert_any_call(608, 24, 9, 9, 4, sharky.GREEN)

    def test_disconnected_header_has_red_dot(self):
        self.app.draw_header("Icarus", False)
        self.app.screen.rounded.assert_any_call(608, 24, 9, 9, 4, sharky.RED)
        self.assertIn("ESP-32 disconnected", [call.args[0] for call in self.app.screen.text.call_args_list])

    def test_reboot_confirmation_defaults_to_cancel(self):
        self.app.page = sharky.REBOOT
        self.usb.state = DiagnosticState()
        self.app.handle("select")
        self.app.handle("select")
        self.usb.reboot.assert_not_called()
        self.app.handle("select")
        self.app.handle("down")
        self.app.handle("select")
        self.usb.reboot.assert_called_once()

    def test_observation_details_scroll_to_result_and_keep_focus_on_back(self):
        self.app.page = sharky.WIFI
        observations = tuple(Observation(f"Network {i}", -60, 6, f"address {i}") for i in range(12))
        self.usb.state = DiagnosticState(wifi=ScanResult("12 found", observations))
        self.assertFalse(any(row[0].startswith("Network") for row in self.app.menu_rows(self.usb.state)))
        self.app.open_panel("Wi-Fi results")
        index = next(index for index, row in enumerate(self.app.menu_rows(self.usb.state)) if row[0] == "Network 11")
        for _ in range(index):
            self.app.handle("down")
        self.app.handle("select")
        self.assertEqual(self.app.detail[0], "Network 11")
        self.app.handle("back")
        self.assertIsNone(self.app.detail)
        self.assertEqual(self.app.cursor, index)

    def test_wifi_and_bluetooth_sort_observed_devices(self):
        records = (Observation("Beta", -70), Observation("Gamma", -42), Observation("Alpha", -55))
        for page, mode in sharky.RADIOS.items():
            self.app.page = page
            state = DiagnosticState(wifi=ScanResult(observations=records), ble=ScanResult(observations=records))
            self.app.sort_mode = 0
            self.app.panels.clear()
            self.app.open_panel("Wi-Fi results" if mode == "wifi" else "BLE results")
            sort_action = next(row[2] for row in self.app.menu_rows(state) if row[0] == "Sort observations")
            self.app.activate(sort_action)
            self.assertEqual([row[0] for row in self.app.observation_rows(mode, records)], ["Gamma", "Alpha", "Beta"])
            self.app.activate(sort_action)
            self.assertEqual([row[0] for row in self.app.observation_rows(mode, records)], ["Alpha", "Beta", "Gamma"])
    def test_observation_fields_and_optional_address(self):
        ap = parse_observation("wifi", b"> -61 Ch: 6 01:02:03:04:05:06 ESSID: Lab network\r")
        self.assertEqual((ap.name, ap.channel, ap.rssi), ("Lab network", 6, -61))
        self.assertEqual(ap.address, "01:02:03:04:05:06")
        self.assertIsNone(parse_observation("wifi", b"-61 Ch: 50 01:02:03:04:05:06 ESSID: Wrong band"))
        ble = parse_observation("ble", b"> -59 Device: Example BLE")
        self.assertEqual((ble.name, ble.rssi, ble.address), ("Example BLE", -59, ""))

    def test_machine_reply_rejects_other_transactions_and_errors(self):
        reply = b'> @MARAUDER:{"protocol":1,"tx":"1234","command":"protocolinfo","status":"success"}\r\n'
        self.assertEqual(machine_info(reply, b"1234")["protocol"], 1)
        self.assertIsNone(machine_info(reply, b"4321"))
        self.assertIsNone(machine_info(reply.replace(b"success", b"error"), b"1234"))

    def test_firmware_cache_response_is_labeled_separately_from_live_beacons(self):
        send = Mock()
        read = Mock(return_value=b"#list -a\r\n[0][CH:6] Lab Wi-Fi -52 (selected)\r\n"
                                 b"[1][CH:0] Invalid -59\r\n> ")
        rows = cached_inventory("wifi", send, read, Event())
        send.assert_called_once_with(b"list -a\n")
        self.assertEqual([(row.name, row.channel, row.rssi, row.address) for row in rows],
                         [("Lab Wi-Fi", 6, -52, "")])

    def test_ble_cache_matches_the_firmware_format(self):
        send = Mock()
        read = Mock(return_value=b"#list -b\r\n[0][RSSI:-57] Icarus QA\r\n[1][RSSI:-82] 01:02:03:04:05:06\r\n> ")
        rows = cached_inventory("ble", send, read, Event())
        send.assert_called_once_with(b"list -b\n")
        self.assertEqual([(row.name, row.rssi) for row in rows], [("Icarus QA", -57), ("Unnamed BLE device", -82)])

    def test_channel_summary_uses_only_observed_access_points(self):
        rows = (Observation("first", -60, 6), Observation("second", -81, 6),
                Observation("third", -48, 1), Observation("BLE test", -49))
        self.assertEqual(sharky.channel_summary(rows), ((1, 1, -48, -48), (6, 2, -60, -70.5)))

    def test_command_console_sends_only_registered_syntax(self):
        with patch("icarus_usb.serial_link") as serial:
            with self.assertRaises(UsbError):
                console_read("channel -s 52", 115200, Event())
            serial.assert_not_called()
            send = Mock()
            read = Mock(return_value=b"> #channel\r\n6\r\n> ")
            serial.return_value = nullcontext((send, read))
            self.assertEqual(console_read("channel", 115200, Event()), ("6",))
            send.assert_called_once_with(b"channel\n")

    def test_channel_tile_uses_only_the_selected_receiver_channel(self):
        self.app.page = sharky.WIFI
        self.usb.state = DiagnosticState()
        self.usb.execute.return_value = ""
        self.app.open_panel("General")
        self.app.cursor = next(i for i, row in enumerate(self.app.menu_rows(self.usb.state)) if row[2][0] == "set_channel")
        self.app.handle("right")
        self.app.handle("select")
        self.usb.execute.assert_called_once_with("channel -s 2")

    def test_console_requires_matching_echo_and_times_out(self):
        send = Mock()
        read = Mock(return_value=b"> #info\r\nFirmware: Other\r\n> ")
        with patch("icarus_usb.serial_link", return_value=nullcontext((send, read))), \
                patch("icarus_usb.time.monotonic", side_effect=(0, .01, 3)):
            with self.assertRaisesRegex(UsbError, "Timed out"):
                console_read("list -a", 115200, Event())

    def test_help_waits_for_inventory_commands_and_filters_other_entries(self):
        send = Mock()
        read = Mock(side_effect=[b"#help\r\nchannel [-s <channel>]\r\n> ",
                                 b"sniffbeacon\r\nlist -a\r\nsniffbt\r\nattack\r\n> "])
        with patch("icarus_usb.serial_link", return_value=nullcontext((send, read))):
            lines = console_read("help", 115200, Event())
        self.assertEqual(len(lines), 7)
        self.assertIn("sniffbeacon", lines)
        self.assertTrue(any(line.startswith("sniffbt -t ibeacon ·") for line in lines))
        self.assertFalse(any(line.startswith("attack ") for line in lines))

    def test_help_opens_console_with_selected_command(self):
        self.app.page = sharky.HELP
        self.usb.execute.return_value = ""
        self.app.handle("down")
        self.app.handle("select")
        self.assertEqual(self.app.page, sharky.CONSOLE)
        self.usb.execute.assert_called_once_with("info")

    def test_probe_opens_result_page_immediately_and_back_stops(self):
        self.usb.state = DiagnosticState()
        self.usb.execute.return_value = ""
        self.app.page = sharky.WIFI
        self.app.open_panel("Sniffers")
        self.app.handle("select")
        self.usb.execute.assert_called_once_with("sniffprobe", continuous=True)
        self.assertEqual(self.app.panels[-1][0], "Probe activity")
        self.assertEqual(self.app.menu_rows(self.usb.state)[0][2], ("none",))
        self.usb.state = DiagnosticState(active_scan="probe", probe_counts=((6, 3),))
        self.assertEqual(self.app.menu_rows(self.usb.state)[0][0], "Channel 06")
        self.app.handle("back")
        self.usb.stop_scan.assert_called_once()

    def test_probe_opens_even_when_transport_is_unavailable(self):
        self.usb.state = DiagnosticState()
        self.usb.execute.return_value = "Connect a verified device"
        self.app.page = sharky.WIFI
        self.app.open_panel("Sniffers")
        self.app.handle("select")
        self.assertEqual(self.app.panels[-1][0], "Probe activity")
        self.assertEqual(self.app.menu_rows(self.usb.state)[0][1], "Connect a verified device")
        self.app.handle("back")
        self.usb.stop_scan.assert_not_called()

    def test_attack_catalog_has_no_send_action(self):
        self.app.page = sharky.WIFI
        self.app.open_panel("Attacks")
        self.app.handle("select")
        self.assertEqual(self.app.detail[0], "Beacon Spam List")
        self.usb.execute.assert_not_called()

    def test_wifi_menu_order_and_restricted_entries(self):
        self.usb.state = DiagnosticState()
        self.app.page = sharky.WIFI
        self.assertEqual([row[0] for row in self.app.menu_rows(self.usb.state)],
                         ["Sniffers", "Scanners", "Wardriving", "Attacks", "General"])
        sniffers = self.app.panel_rows("Sniffers", self.usb.state)
        self.assertEqual([row[0] for row in sniffers], [
            "Probe Request Sniff", "Beacon Sniff", "Deauth Sniff", "Packet Count", "Raw Capture",
            "Detect Pine + Pwnagotchi", "Detect Multissid", "Scan AP", "Station Sniff",
        ])
        for section in ("Attacks", "Bluetooth Attacks", "Scanners", "Wardriving"):
            rows = self.app.panel_rows(section, self.usb.state)
            self.assertTrue(rows)
            for _, _, action in rows:
                self.assertEqual(action[0], "detail")
                self.app.activate(action)
        self.usb.execute.assert_not_called()

    def test_general_exposes_ssid_inventory_and_confirms_saved_wifi(self):
        self.usb.state = DiagnosticState()
        self.usb.execute.return_value = ""
        self.app.page = sharky.WIFI
        self.app.open_panel("General")
        self.app.cursor = 3
        self.app.handle("select")
        self.usb.execute.assert_called_once_with("list -s")
        self.assertEqual(self.app.panels[-1][0], "SSID inventory")
        self.usb.state = DiagnosticState(ssid_reply=("[0] Lab", "0 selected"), ssid_status="1 SSID entries")
        rows = self.app.menu_rows(self.usb.state)
        self.assertEqual(rows[0][:2], ("Refresh", "1 SSID entries"))
        self.assertEqual(rows[1][0], "[0] Lab")
        self.app.handle("back")
        self.app.handle("down")
        self.app.handle("select")
        self.app.handle("select")
        self.assertEqual(self.app.panels[-1][0], "General")
        self.assertEqual(self.usb.execute.call_count, 1)
        self.app.handle("select")
        self.app.handle("down")
        self.app.handle("select")
        self.usb.execute.assert_called_with(JOIN_SAVED_WIFI, saved_wifi_confirmed=True)
        self.assertEqual(self.app.page, sharky.CONSOLE)
        self.app.handle("back")
        self.assertEqual(self.app.panels[-1][0], "General")
        self.assertEqual(self.app.cursor, 4)

    def test_ssid_inventory_distinguishes_empty_firmware_reply_from_error(self):
        self.assertEqual(ssid_inventory_status(("0 selected",)), "ESP32 SSID inventory is empty")
        self.assertEqual(ssid_inventory_status(("[0] Workshop (selected)", "1 selected")), "1 SSID entries")
        self.assertEqual(ssid_inventory_status(("Unknown command",)), "Unexpected SSID inventory reply")

    def test_saved_wifi_wire_and_status_are_derived_from_firmware_reply(self):
        send = Mock()
        read = Mock(return_value=b"#join -s\r\nThere are no saved WiFi credentials\r\n> ")
        with patch("icarus_usb.serial_link", return_value=nullcontext((send, read))):
            lines = console_read(JOIN_SAVED_WIFI, 115200, Event())
        send.assert_called_once_with(b"join -s\n")
        self.assertEqual(saved_wifi_status(lines), "ESP32 has no saved Wi-Fi profiles")
        self.assertEqual(saved_wifi_status(("Connected to saved WiFi: Lab",)), "Connected to saved Wi-Fi")
        self.assertEqual(saved_wifi_status(("Could not connect to any saved WiFi network",)),
                         "ESP32 could not connect to a saved Wi-Fi network")
        self.assertEqual(saved_wifi_status(("Unknown command",)), "Firmware did not confirm a Wi-Fi connection")
        with patch("icarus_usb.Thread"):
            diagnostics = Diagnostics()
        self.assertIn("Confirm", diagnostics.execute(JOIN_SAVED_WIFI))
        self.assertIn("unavailable", diagnostics.execute("join -a 0"))
        self.assertEqual(diagnostics.pending, "")

    def test_manual_console_keeps_exact_allowlist(self):
        self.app.page = sharky.CONSOLE
        self.app.handle("edit")
        self.app.keyboard.value = "channel -s 6"
        self.app.handle("start")
        self.usb.execute.assert_called_once_with("channel -s 6")
        with patch("icarus_usb.serial_link") as serial:
            with self.assertRaises(UsbError):
                console_read("channel\nreboot", 115200, Event())
            serial.assert_not_called()

    def test_history_recalls_successfully_queued_diagnostics(self):
        self.app.page = sharky.CONSOLE
        self.usb.execute.return_value = ""
        self.app.send_command("channel")
        self.app.send_command("info")
        self.app.handle("edit")
        self.app.handle("prev_tab")
        self.assertEqual(self.app.keyboard.value, "info")
        self.app.handle("prev_tab")
        self.assertEqual(self.app.keyboard.value, "channel")
        self.app.handle("next_tab")
        self.app.handle("next_tab")
        self.assertEqual(self.app.keyboard.value, "")

    def test_snapshot_and_filter_use_observations(self):
        self.app.result_filter["wifi"] = "lab"
        rows = (Observation("Lab network", -53, 6, "01:02:03:04:05:06"), Observation("Other", -65, 3))
        self.assertEqual(len(self.app.observation_rows("wifi", rows)), 1)
        self.usb.state = DiagnosticState()
        with tempfile.TemporaryDirectory() as temp, patch.object(sharky, "EXPORTS", Path(temp)):
            self.app.export_results("wifi", ScanResult("2 found", rows))
            export, = Path(temp).glob("*.json")
            snapshot = json.loads(export.read_text())
            self.assertEqual(snapshot["observations"][0], {"name": "Lab network", "rssi_dbm": -53, "channel": 6})
            self.assertNotIn("01:02:03:04:05:06", export.read_text())

    def test_machine_backup_error_and_success_keep_firmware_frame(self):
        error = (b'@MARAUDER:{"protocol":1,"tx":"test-1","command":"backupstatus",'
                 b'"status":"error","code":"SD_NOT_READY","files":0,"bytes":0}')
        success = error.replace(b'"error","code":"SD_NOT_READY","files":0,"bytes":0',
                                b'"success","code":"OK","files":2,"bytes":128')
        for raw, expected in ((error, "Firmware error: SD_NOT_READY"),
                              (success, "Backup status: 2 files, 128 bytes")):
            send = Mock()
            read = Mock(side_effect=[b'@MARAUDER:{"protocol":1,"tx":"wrong"}\n', raw[:35], raw[35:] + b"\n"])
            with patch("icarus_usb.serial_link", return_value=nullcontext((send, read))):
                self.assertEqual(console_read("backupstatus --machine test-1", 115200, Event()),
                                 (expected, raw.decode()))
            send.assert_called_once_with(b"backupstatus --machine test-1\n")

    def test_scan_cancellation_waits_for_stop_acknowledgement(self):
        cancel = Event()
        send = Mock()
        def publish(rows):
            if rows:
                cancel.set()
        read = Mock(side_effect=[b"-55 Ch: 6 01:02:03:04:05:06 ESSID: Lab\r\n", b"Stopping WiFi tran/recv\r\n"])
        with patch("icarus_usb.serial_link", return_value=nullcontext((send, read))):
            self.assertFalse(scan("wifi", 115200, cancel, publish))
        self.assertEqual([call.args[0] for call in send.call_args_list], [b"sniffbeacon\n", b"stopscan\n"])

    def test_ibeacon_discards_output_before_mode_confirmation(self):
        cancel = Event()
        send = Mock()
        stop_ack = b"Stopping WiFi tran/recv\r\n"
        read = Mock(side_effect=[stop_ack,
                                 b"-50 Device: Stale\r\nStartingiBeacon sniff. Stop with stopscan\r\n"
                                 b"-55 Device: Lab\r\n", stop_ack])
        published = []

        def publish(rows):
            published.extend(item.name for item in rows)
            if rows:
                cancel.set()

        with patch("icarus_usb.serial_link", return_value=nullcontext((send, read))):
            self.assertFalse(scan("ibeacon", 115200, cancel, publish))
        self.assertTrue(published)
        self.assertEqual(set(published), {"Lab"})
        self.assertEqual([call.args[0] for call in send.call_args_list],
                         [b"stopscan\n", b"sniffbt -t ibeacon\n", b"stopscan\n"])

    def test_sd_stream_validates_chunks_length_and_checksum(self):
        content = b"  unmodified line\nsecond line\n"
        prefix = b'@MARAUDER:{"protocol":1,"command":"sdstream",'
        begin = prefix + f'"status":"begin","encoding":"base64","bytes":{len(content)}}}\n'.encode()
        data = b"@MARAUDER:DATA:" + base64.b64encode(content) + b"\r\n"
        good_end = prefix + f'"status":"success","bytes":{len(content)},"crc32":"{zlib.crc32(content):08x}"}}\n'.encode()
        bad_end = good_end.replace(f"{zlib.crc32(content):08x}".encode(), b"00000000")
        command = "sdstream /diagnostics/sample.txt"
        for valid, ending in ((True, good_end), (False, bad_end)):
            send = Mock()
            read = Mock(side_effect=[begin[:9], begin[9:] + data[:-2], data[-2:] + ending])
            with patch("icarus_usb.serial_link", return_value=nullcontext((send, read))):
                if valid:
                    self.assertEqual(stream_sd_text(command, 115200, Event())[-2:], ("  unmodified line", "second line"))
                else:
                    with self.assertRaisesRegex(UsbError, "CRC"):
                        stream_sd_text(command, 115200, Event())
            send.assert_called_once_with(command.encode() + b"\n")
        with patch("icarus_usb.serial_link") as link, self.assertRaises(UsbError):
            stream_sd_text("sdstream /diagnostics/../other.txt", 115200, Event())
        link.assert_not_called()

    def test_usb_removal_clears_fields_and_reconnection_identifies_new_port(self):
        with patch("icarus_usb.Thread"):
            diagnostics = Diagnostics()
        fields = (("Version", "v1.21.1"),)
        checkpoints = []
        def wait(_):
            checkpoints.append(diagnostics.state)
            if len(checkpoints) == 3:
                diagnostics.stop.set()
        diagnostics.wake.wait = wait
        with patch("icarus_usb.bridges", side_effect=[((8, 1),), (), ((8, 2),)]), \
                patch("icarus_usb.identify", return_value=(fields, ())) as identify:
            diagnostics.run()
        self.assertEqual([state.fields for state in checkpoints], [fields, (), fields])
        self.assertEqual(checkpoints[1].status, "ESP32 disconnected")
        self.assertEqual(identify.call_count, 2)

    def test_probe_scan_counts_channels_without_retaining_names_or_addresses(self):
        stop = Event()
        send = Mock()
        read = Mock(side_effect=[b"-55 Ch: 6 Client: 01:02:03:04:05:06 Requesting: PrivateName\r\n",
                                 b"Stopping WiFi tran/recv\r\n"])
        rows = []
        trace = []

        def publish(counts):
            rows.extend(counts)
            stop.set()

        with patch("icarus_usb.serial_link", return_value=nullcontext((send, read))):
            observe_probes(115200, stop, publish, trace.append)
        self.assertEqual(rows, [(6, 1)])
        self.assertEqual(trace, ["Stopping WiFi tran/recv"])
        self.assertEqual([call.args[0] for call in send.call_args_list], [b"sniffprobe\n", b"stopscan\n"])

    def test_ap_info_checks_firmware_index_before_sending(self):
        send = Mock()
        read = Mock(side_effect=[b"#list -a\r\n[4][CH:6] Lab -40\r\n> ",
                                 b"#info -a 4\r\n  Stations: 2\r\nComplete EAPOL: TRUE\r\n> "])
        with patch("icarus_usb.serial_link", return_value=nullcontext((send, read))):
            self.assertEqual(console_read("info -a 4", 115200, Event()), ("  Stations: 2",))
        self.assertEqual([call.args[0] for call in send.call_args_list], [b"list -a\n", b"info -a 4\n"])

    def test_radio_inventory_selection_opens_results(self):
        self.app.page = sharky.BLUETOOTH
        self.usb.state = DiagnosticState()
        self.usb.execute.return_value = ""
        self.app.open_panel("BLE Sniffers")
        self.app.cursor = next(i for i, row in enumerate(self.app.menu_rows(self.usb.state)) if row[0] == "BLE inventory")
        self.app.handle("select")
        self.usb.execute.assert_called_once_with("list -b")
        self.assertEqual(self.app.panels[-1][0], "BLE results")

    def test_rejected_probe_observation_explains_error_on_result_page(self):
        self.app.page = sharky.WIFI
        self.usb.state = DiagnosticState()
        self.usb.execute.return_value = "Connect a verified Marauder v1.21.1 device"
        self.app.open_panel("Sniffers")
        self.app.handle("select")
        self.assertEqual(self.app.panels[-1][0], "Probe activity")
        self.assertIn("Connect", self.app.probe_launch_error)
