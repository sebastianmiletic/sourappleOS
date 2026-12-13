"""Keep a stopped game's audio client out of the music output graph."""

from contextlib import contextmanager
import json
import os
import time

from connectivity import command, pipewire_nodes

METADATA = "target.object"


def game_streams(objects, group):
    clients = {
        item["id"]: item.get("info", {}).get("props", {}).get("application.process.id")
        for item in objects if item["type"] == "PipeWire:Interface:Client"
    }
    streams = {}
    for item in objects:
        if item["type"] != "PipeWire:Interface:Node":
            continue
        props = item.get("info", {}).get("props", {})
        if props.get("media.class") != "Stream/Output/Audio":
            continue
        pid = props.get("application.process.id") or clients.get(props.get("client.id"))
        try:
            if pid and os.getpgid(int(pid)) == group:
                streams[item["id"]] = props["object.serial"]
        except (OSError, ValueError, KeyError):
            continue
    return streams


def default_metadata(objects):
    return next((item.get("metadata", []) for item in objects
                 if item.get("props", {}).get("metadata.name") == "default"), [])


def find_sink(objects, name):
    return next((item for item in objects if item["type"] == "PipeWire:Interface:Node"
                 and item.get("info", {}).get("props", {}).get("node.name") == name), None)


def set_target(node, value, value_type):
    command("pw-metadata", "-n", "default", str(node), METADATA, value, value_type, timeout=.4)


@contextmanager
def isolate_game_audio(group):
    objects = pipewire_nodes()
    streams = game_streams(objects, group)
    if not streams:
        yield
        return

    original = {item["subject"]: item for item in default_metadata(objects)
                if item["key"] == METADATA and item["subject"] in streams}
    name = f"sourapple-paused-game-{group}"
    command("pw-cli", "create-node", "adapter",
            "{ factory.name=support.null-audio-sink media.class=Audio/Sink "
            "audio.position=[ FL FR ] object.linger=true priority.session=0 priority.driver=10 "
            f"node.driver=true node.name={name} node.group={name} }}", timeout=.6)
    moved = set()
    try:
        sink = None
        for _ in range(6):
            sink = find_sink(pipewire_nodes(), name)
            if sink:
                break
            time.sleep(.04)
        if sink:
            serial = str(sink["info"]["props"]["object.serial"])
            for node in streams:
                set_target(node, serial, "Spa:Id")
                moved.add(node)
            # Let WirePlumber finish separating the game before stopping its client.
            for _ in range(8):
                graph = pipewire_nodes()
                links = [item["info"] for item in graph if item["type"] == "PipeWire:Interface:Link"
                         and item["info"]["output-node-id"] in moved]
                if links and all(link["input-node-id"] == sink["id"] for link in links):
                    break
                time.sleep(.04)
        yield
    finally:
        graph = pipewire_nodes()
        remaining = {item["id"]: item.get("info", {}).get("props", {}).get("object.serial")
                     for item in graph if item["type"] == "PipeWire:Interface:Node"}
        for node in moved:
            if remaining.get(node) != streams[node]:
                continue
            previous = original.get(node)
            if previous:
                value = previous["value"]
                set_target(node, value if isinstance(value, str) else json.dumps(value), previous["type"])
            else:
                command("pw-metadata", "-d", "-n", "default", str(node), METADATA, timeout=.4)
        if sink := find_sink(graph, name):
            command("pw-cli", "destroy", str(sink["id"]), timeout=.4)
