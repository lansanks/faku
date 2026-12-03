"""Run the isolated UART-to-BLE simulator on RDK X5. No RS485 or motor I/O."""
import argparse
import ctypes
import fcntl
import json
from pathlib import Path
import signal
import termios
import time

import dbus
import dbus.service
import serial
from dbus.mainloop.glib import DBusGMainLoop

from bridge_state import (FITDECK_EVENT, FITDECK_SERVICE, PROBE, State, describe_packet,
                          selector_probe)
from ble_support import AD, BLUEZ, CHAR, OM, PROP, SERVICE, Advertisement, Object

ROOT = '/com/innox/bridge'
SERVICE_UUID = '70a20001-65a9-4edd-a3f1-fa6bf01230ab'
STATE_UUID = '70a20002-65a9-4edd-a3f1-fa6bf01230ab'
NAME = 'FitDeck'
FITDECK_ROOT = ROOT + '/fitdeck'


class Snapshot(Object):
    def __init__(self, bus, state):
        super().__init__(bus, ROOT + '/service/state', CHAR, {
            'UUID': STATE_UUID, 'Service': dbus.ObjectPath(ROOT + '/service'),
            'Flags': dbus.Array(['read', 'notify'], signature='s'),
        })
        self.state = state
        self.notifying = False

    @dbus.service.method(CHAR, in_signature='a{sv}', out_signature='ay')
    def ReadValue(self, options):
        return dbus.ByteArray(self.state.snapshot()[int(options.get('offset', 0)):])

    @dbus.service.method(CHAR, in_signature='', out_signature='')
    def StartNotify(self):
        self.notifying = True
        self.publish()

    @dbus.service.method(CHAR, in_signature='', out_signature='')
    def StopNotify(self):
        self.notifying = False

    @dbus.service.signal(PROP, signature='sa{sv}as')
    def PropertiesChanged(self, interface, changed, invalidated):
        pass

    def publish(self):
        if self.notifying:
            self.PropertiesChanged(CHAR, {'Value': dbus.ByteArray(self.state.snapshot())}, [])


class Event(Object):
    """FitDeck write characteristic, identical contract to the repository board."""

    def __init__(self, bus, state):
        super().__init__(bus, FITDECK_ROOT + '/event', CHAR, {
            'UUID': FITDECK_EVENT, 'Service': dbus.ObjectPath(FITDECK_ROOT),
            'Flags': dbus.Array(['write'], signature='s'),
        })
        self.state = state

    @dbus.service.method(CHAR, in_signature='aya{sv}', out_signature='')
    def WriteValue(self, data, options):
        try:
            if options.get('offset', 0):
                raise ValueError('不支持分段写入')
            message, preset = describe_packet(bytes(data))
        except ValueError as exc:
            raise dbus.DBusException(str(exc), name=BLUEZ + '.Error.Failed') from exc
        if preset is not None:
            self.state.update(self.state.mode, preset, preset)
        peer = str(options.get('device', '手机')).split('/')[-1]
        print(f'{peer}  {message}', flush=True)


class Application(dbus.service.Object):
    def __init__(self, bus, state):
        super().__init__(bus, ROOT)
        self.snapshot = Snapshot(bus, state)
        self.objects = [Object(bus, ROOT + '/service', SERVICE, {
            'UUID': SERVICE_UUID, 'Primary': dbus.Boolean(True),
        }), self.snapshot, Object(bus, FITDECK_ROOT, SERVICE, {
            'UUID': FITDECK_SERVICE, 'Primary': dbus.Boolean(True),
        }), Event(bus, state)]

    @dbus.service.method(OM, out_signature='a{oa{sa{sv}}}')
    def GetManagedObjects(self):
        return {obj.path: {obj.interface: obj.props} for obj in self.objects}


def run(port, write_display, demo_cycle=False, page_probe=False, display_check=False, tile_map=(), selector_input=False, ble=True):
    DBusGMainLoop(set_as_default=True)
    bus = dbus.SystemBus()
    state = State(page_probe=page_probe, selector_input=selector_input)
    adapter = app = advert = None
    try:
        if not ble:
            raise dbus.DBusException('disabled by --no-ble')
        managed = dbus.Interface(bus.get_object(BLUEZ, '/'), OM).GetManagedObjects()
        path = next((p for p, interfaces in managed.items()
                     if 'org.bluez.GattManager1' in interfaces
                     and 'org.bluez.LEAdvertisingManager1' in interfaces
                     and interfaces.get('org.bluez.Adapter1', {}).get('Powered')), None)
        if path is not None:
            adapter = bus.get_object(BLUEZ, path)
    except dbus.DBusException as exc:
        if ble:
            print(f'BLE unavailable at startup (screen loop continues): {exc}', flush=True)
    if adapter is not None:
        app = Application(bus, state)
        advert = Advertisement(bus, ROOT + '/advert', AD, {
            'Type': 'peripheral', 'ServiceUUIDs': dbus.Array([FITDECK_SERVICE], signature='s'),
            'LocalName': NAME,
        })
    else:
        print('No powered BLE adapter (screen loop continues without phone link)', flush=True)

    glib = ctypes.CDLL('libglib-2.0.so.0')
    callback = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p)
    glib.g_timeout_add.argtypes = (ctypes.c_uint, callback, ctypes.c_void_p)
    glib.g_main_loop_new.argtypes = (ctypes.c_void_p, ctypes.c_int)
    glib.g_main_loop_new.restype = ctypes.c_void_p
    for name in ('g_main_loop_run', 'g_main_loop_quit', 'g_main_loop_unref'):
        getattr(glib, name).argtypes = (ctypes.c_void_p,)
        getattr(glib, name).restype = None
    loop = glib.g_main_loop_new(None, 0)
    stopping = failed = False
    next_probe = 0
    previous = None
    display_pending = write_display
    cycle_start = time.monotonic()
    cycle_step = None

    def stop(*_):
        nonlocal stopping
        stopping = True

    def error(message):
        nonlocal failed
        print(f'Bridge error: {message}', flush=True)
        failed = True
        stop()

    def phone_link_error(message):
        # The phone link is optional; a Bluetooth fault must not stop the
        # screen <-> board loop, which is the core function.
        print(f'BLE unavailable (screen loop continues): {message}', flush=True)

    @callback
    def poll(_):
        nonlocal next_probe, previous, display_pending, cycle_step
        if stopping:
            glib.g_main_loop_quit(loop)
            return 0
        try:
            online_before = state.online
            changed = state.feed(port.read(512), accept_events=not (demo_cycle or display_check))
            now = time.monotonic()
            if demo_cycle or display_check:
                step = int((now - cycle_start) // 5) % 3
                if step != cycle_step:
                    cycle_step = step
                    states = ((0, 5, 5), (1, 50, 50), (1, 50, 45)) if display_check else ((0, 0, 0), (1, 50, 50), (1, 50, 45))
                    changed |= state.update(*states[step])
            if changed or (not online_before and state.online):
                display_pending |= write_display or display_check
            if display_pending and state.online:
                port.write(state.display(tile_map))
                display_pending = False
            if selector_input:
                port.write(selector_probe())
            if now >= next_probe:
                port.write(PROBE)
                next_probe = now + 1
            value = state.snapshot()
            if value != previous:
                previous = value
                print(f'SIM snapshot {value.decode()}', flush=True)
                if app is not None:
                    app.snapshot.publish()
        except Exception as exc:
            error(exc)
        return 1

    def register_advert():
        dbus.Interface(adapter, 'org.bluez.LEAdvertisingManager1').RegisterAdvertisement(
            advert.path, {}, reply_handler=lambda: print(f'BLE ready: {NAME}', flush=True), error_handler=phone_link_error)

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    glib.g_timeout_add(40, poll, None)
    if adapter is not None:
        try:
            dbus.Interface(adapter, 'org.bluez.GattManager1').RegisterApplication(
                ROOT, {}, reply_handler=register_advert, error_handler=phone_link_error)
        except dbus.DBusException as exc:
            phone_link_error(exc)
    glib.g_main_loop_run(loop)
    glib.g_main_loop_unref(loop)
    return int(failed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--write-display', action='store_true', help='enable only with the matching screen project')
    modes.add_argument('--demo-cycle', action='store_true', help='publish repeating simulated snapshots without display writes')
    modes.add_argument('--page-probe', action='store_true', help='accept five-page report codes from the probe project')
    modes.add_argument('--display-check', action='store_true', help='cycle repository design display and BLE together')
    parser.add_argument('--tile-map', type=Path, help='compact screen tile map from the matching build')
    parser.add_argument('--no-ble', action='store_true', help='run the screen loop without a phone link')
    parser.add_argument('--selector-input', action='store_true', help='experimental 16-item encoder polling')
    args = parser.parse_args()
    if args.selector_input and not (args.write_display and args.tile_map):
        parser.error('--selector-input requires --write-display and a matching compact tile map')
    tiles = ()
    if args.tile_map:
        if not (args.write_display or args.display_check):
            parser.error('--tile-map requires a display write mode')
        tiles = json.loads(args.tile_map.read_text(encoding='ascii'))
        if not isinstance(tiles, list) or len(tiles) != 7 or any(
                not isinstance(row, list) or len(row) != 51 or any(type(i) is not int or not 0 <= i <= 50 for i in row)
                for row in tiles):
            parser.error('invalid compact tile map')
    with serial.Serial('/dev/ttyS1', 57600, timeout=0, write_timeout=.2, exclusive=True) as port:
        fcntl.ioctl(port.fileno(), termios.TIOCEXCL)
        return run(port, args.write_display, args.demo_cycle, args.page_probe, args.display_check, tiles, args.selector_input, not args.no_ble)


if __name__ == '__main__':
    raise SystemExit(main())
