from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source/explorer"))
import connectivity


def node(node_id, media, **props):
    return {"id": node_id, "info": {"props": {"media.class": media, **props}}}


def link(source, sink):
    return {"type": "PipeWire:Interface:Link", "info": {"output-node-id": source, "input-node-id": sink}}


class BluetoothRoutingTests(unittest.TestCase):
    address = "12:34:56:78:9A:BC"

    def setUp(self):
        self.sink = node(45, "Audio/Sink", **{"node.name": "bluez_output.12_34_56_78_9A_BC.2",
                                              "api.bluez5.profile": "a2dp-sink", "object.serial": 68})

    def test_prefers_a2dp_for_the_selected_device(self):
        headset = node(46, "Audio/Sink", **{"node.name": "bluez_output.12_34_56_78_9A_BC.1"})
        other = node(47, "Audio/Sink", **{"node.name": "bluez_output.AA_BB_CC_DD_EE_FF.2"})
        self.assertEqual(connectivity.bluetooth_sink([headset, other, self.sink], self.address), self.sink)

    def test_repairs_default_and_moves_only_playback_streams_on_speakers(self):
        nodes = [self.sink, node(1, "Audio/Sink", **{"node.name": "alsa_output.builtin"}),
                 node(21, "Stream/Output/Audio"), node(22, "Stream/Output/Audio"),
                 node(23, "Stream/Input/Audio"), link(21, 1), link(21, 1), link(22, 45), link(23, 1)]
        with patch.object(connectivity, "command", return_value='node.name = "alsa_output.builtin"') as command:
            connectivity.keep_audio_route(nodes, self.sink)
            self.assertEqual([call.args for call in command.call_args_list], [
                ("wpctl", "inspect", "@DEFAULT_AUDIO_SINK@"), ("wpctl", "set-default", "45"),
                ("pw-metadata", "-n", "default", "21", "target.object", "68", "Spa:Id"),
            ])
