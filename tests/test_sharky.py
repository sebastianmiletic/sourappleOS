from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source/explorer"))
import sharky
from icarus_usb import DiagnosticState, Observation, ScanResult, UsbError, cached_inventory, console_read, machine_info, parse_observation
from threading import Event
from contextlib import nullcontext


class IcarusTests(unittest.TestCase):
    def setUp(self):
        replacement = patch.object(sharky, "Diagnostics")
        self.addCleanup(replacement.stop)
        self.usb = replacement.start().return_value
        self.app = sharky.Sharky(Mock())

    def test_wi_fi_action_is_fixed_to_inventory(self):
        self.app.handle("next_tab")
        self.app.handle("select")
        self.app.handle("select")
        self.usb.toggle_scan.assert_called_once_with("wifi")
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
        self.assertEqual(art.name, "icarus-wifi.png")
        self.assertEqual(x + width / 2, 320)
        self.assertIsNone(self.app.slide_started)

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
        for _ in range(15):
            self.app.handle("down")
        self.app.handle("select")
        self.assertEqual(self.app.detail[0], "Network 11")
        self.app.handle("back")
        self.assertIsNone(self.app.detail)
        self.assertEqual(self.app.cursor, 15)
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
                console_read("channel -s 6", 115200, Event())
            serial.assert_not_called()
            send = Mock()
            read = Mock(return_value=b"> #channel\r\n6\r\n> ")
            serial.return_value = nullcontext((send, read))
            self.assertEqual(console_read("channel", 115200, Event()), ("6",))
            send.assert_called_once_with(b"channel\n")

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
        self.assertEqual(len(lines), 5)
        self.assertTrue(any(line.startswith("sniffbeacon ") for line in lines))
        self.assertFalse(any(line.startswith("attack ") for line in lines))

    def test_help_opens_console_with_selected_command(self):
        self.app.page = sharky.HELP
        self.app.handle("down")
        self.app.handle("select")
        self.assertEqual(self.app.page, sharky.CONSOLE)
        self.assertTrue(self.app.command_picker)
        self.usb.execute.return_value = ""
        self.app.handle("select")
        self.usb.execute.assert_called_once_with("protocolinfo --machine <transaction-id>")
