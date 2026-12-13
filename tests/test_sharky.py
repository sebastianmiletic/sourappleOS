from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source/explorer"))
import sharky
from icarus_usb import cached_access_points, machine_info, parse_observation
from threading import Event


class IcarusTests(unittest.TestCase):
    def setUp(self):
        replacement = patch.object(sharky, "Diagnostics")
        self.addCleanup(replacement.stop)
        self.usb = replacement.start().return_value
        self.app = sharky.Sharky(Mock())

    def test_wi_fi_action_is_fixed_to_inventory(self):
        self.app.handle("down")
        self.app.handle("select")
        self.app.handle("select")
        self.usb.toggle_scan.assert_called_once_with("wifi")
        self.app.handle("back")
        self.usb.stop_scan.assert_called_once()
        self.assertIsNone(self.app.page)

    def test_device_refresh_and_baud_controls(self):
        self.app.handle("select")
        self.app.handle("select")
        self.usb.refresh.assert_called_once_with()
        self.app.handle("native")
        self.usb.refresh.assert_called_with(step=1)

    def test_no_launch_animation(self):
        self.app.last_state = self.usb.state
        self.assertFalse(self.app.animating())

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
        rows = cached_access_points(send, read, Event())
        send.assert_called_once_with(b"list -a\n")
        self.assertEqual([(row.name, row.channel, row.rssi, row.address) for row in rows],
                         [("Lab Wi-Fi", 6, -52, "")])
