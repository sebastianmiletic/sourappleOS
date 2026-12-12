"""Export the shared music transport to BlueZ for AVRCP headsets."""

from ctypes import CDLL, CFUNCTYPE, POINTER, Structure, c_char_p, c_int, c_uint, c_void_p, string_at
import json
from pathlib import Path

import music_store as store

BLUEZ = b"org.bluez"
ADAPTER = b"org.bluez.Media1"
PLAYER = b"org.mpris.MediaPlayer2.Player"
PATH = b"/org/mpris/MediaPlayer2"
PROPERTIES = b"org.freedesktop.DBus.Properties"
ACTIONS = {"Play": "resume", "Pause": "pause", "PlayPause": "music", "Stop": "stop",
           "Next": "next", "Previous": "previous"}
CAPABILITIES = {"CanControl": True, "CanPlay": True, "CanPause": True, "CanGoNext": True,
                "CanGoPrevious": True, "CanSeek": False}
XML = ('<node><interface name="org.mpris.MediaPlayer2.Player">'
       + "".join(f'<method name="{name}"/>' for name in ACTIONS)
       + "".join(f'<property name="{name}" type="b" access="read"/>' for name in CAPABILITIES)
       + '<property name="PlaybackStatus" type="s" access="read"/>'
       + '<property name="Metadata" type="a{sv}" access="read"/></interface></node>').encode()

METHOD = CFUNCTYPE(None, c_void_p, c_char_p, c_char_p, c_char_p, c_char_p, c_void_p, c_void_p, c_void_p)
PROPERTY = CFUNCTYPE(c_void_p, c_void_p, c_char_p, c_char_p, c_char_p, c_char_p, c_void_p, c_void_p)


class VTable(Structure):
    _fields_ = [("method", METHOD), ("property", PROPERTY), ("setter", c_void_p),
                ("padding", c_void_p * 8)]


def run(stop):
    try:
        gio = CDLL("libgio-2.0.so.0")
    except OSError:
        return
    p, s, i, u = c_void_p, c_char_p, c_int, c_uint

    def bind(name, result, *arguments):
        function = getattr(gio, name)
        function.restype, function.argtypes = result, arguments
        return function

    new_context = bind("g_main_context_new", p)
    push_context = bind("g_main_context_push_thread_default", None, p)
    pop_context = bind("g_main_context_pop_thread_default", None, p)
    unref_context = bind("g_main_context_unref", None, p)
    iterate = bind("g_main_context_iteration", i, p, i)
    get_bus = bind("g_bus_get_sync", p, i, p, p)
    unref_object = bind("g_object_unref", None, p)
    parse_xml = bind("g_dbus_node_info_new_for_xml", p, s, p)
    lookup_interface = bind("g_dbus_node_info_lookup_interface", p, p, s)
    unref_xml = bind("g_dbus_node_info_unref", None, p)
    register_object = bind("g_dbus_connection_register_object", u, p, s, p, POINTER(VTable), p, p, p)
    unregister_object = bind("g_dbus_connection_unregister_object", i, p, u)
    call = bind("g_dbus_connection_call_sync", p, p, s, s, s, s, p, p, i, i, p, p)
    emit = bind("g_dbus_connection_emit_signal", i, p, s, s, s, s, p, p)
    parse = bind("g_variant_parse", p, p, s, p, p, p)
    print_variant = bind("g_variant_print", p, p, i)
    release = bind("g_free", None, p)
    unref_variant = bind("g_variant_unref", None, p)
    return_value = bind("g_dbus_method_invocation_return_value", None, p, p)
    return_error = bind("g_dbus_method_invocation_return_dbus_error", None, p, s, s)
    def quote(value):
        return json.dumps(value, ensure_ascii=False)

    def properties(state):
        status = "Paused" if state.get("paused") else "Playing" if state else "Stopped"
        fields = {"PlaybackStatus": quote(status)}
        for name, enabled in CAPABILITIES.items():
            fields[name] = "true" if enabled else "false"
        if state:
            title = quote(store.track_title(state))
            artist = quote(state.get("artist") or "")
            fields["Metadata"] = ("{'mpris:trackid': <objectpath '/org/mpris/MediaPlayer2/track'>, "
                                  f"'xesam:title': <{title}>, 'xesam:artist': <[{artist}]>, "
                                  f"'mpris:length': <int64 {int(state.get('duration', 0) * 1000000)}>}}")
        else:
            fields["Metadata"] = "@a{sv} {}"
        return fields

    def dictionary(fields):
        return "{" + ", ".join(f"'{key}': <{value}>" for key, value in fields.items()) + "}"

    @METHOD
    def method(_, sender, path, interface, name, parameters, invocation, data):
        try:
            store.player(ACTIONS[name.decode()])
        except (OSError, ValueError) as error:
            return_error(invocation, b"org.freedesktop.DBus.Error.Failed", str(error).encode())
        else:
            return_value(invocation, None)

    @PROPERTY
    def property_value(_, sender, path, interface, name, error, data):
        return parse(None, properties(store.current())[name.decode()].encode(), None, None, None)

    vtable = VTable(method, property_value, None)
    context = new_context()
    push_context(context)
    bus = node = registration = None
    registered = set()
    try:
        bus = get_bus(1, None, None)  # G_BUS_TYPE_SYSTEM
        if not bus:
            return
        node = parse_xml(XML, None)
        registration = register_object(bus, PATH, lookup_interface(node, PLAYER), vtable, None, None, None)
        if not registration:
            return
        previous = {}
        owner = None
        rounds = 0
        while not stop.is_set():
            while iterate(context, 0):
                pass
            fields = properties(store.current())
            if fields != previous and registered:
                changes = dictionary({key: value for key, value in fields.items() if previous.get(key) != value})
                parameters = parse(None, f"('{PLAYER.decode()}', {changes}, @as [])".encode(), None, None, None)
                emit(bus, BLUEZ, PATH, PROPERTIES, b"PropertiesChanged", parameters, None)
            previous = fields
            if rounds % 16 == 0:
                parameters = parse(None, b"('org.bluez',)", None, None, None)
                reply = call(bus, b"org.freedesktop.DBus", b"/org/freedesktop/DBus",
                             b"org.freedesktop.DBus", b"GetNameOwner", parameters, None, 0, 750, None, None)
                current_owner = None
                if reply:
                    value = print_variant(reply, 0)
                    current_owner = string_at(value)
                    release(value)
                    unref_variant(reply)
                if owner != current_owner:
                    registered.clear()
                    owner = current_owner
                adapters = {f"/org/bluez/{path.name}".encode() for path in Path("/sys/class/bluetooth").glob("hci[0-9]*")
                            if path.name[3:].isdigit()}
                registered &= adapters
                for adapter in (adapters - registered if owner else ()):
                    parameters = parse(None, f"(objectpath '{PATH.decode()}', {dictionary(fields)})".encode(),
                                       None, None, None)
                    reply = call(bus, BLUEZ, adapter, ADAPTER, b"RegisterPlayer", parameters,
                                 None, 0, 750, None, None)
                    if reply:
                        registered.add(adapter)
                        unref_variant(reply)
            rounds += 1
            stop.wait(.25)
    finally:
        # The watch process owns this D-Bus connection. BlueZ removes its player when it exits.
        if registration:
            unregister_object(bus, registration)
        if node:
            unref_xml(node)
        if bus:
            unref_object(bus)
        pop_context(context)
        unref_context(context)
