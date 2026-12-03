#!/usr/bin/env python3
"""前台 BLE 外设：手机写入一个短数据包，当前终端打印一行。"""
import argparse
from datetime import datetime
import sys

SERVICE = "af619001-fb80-42d2-b745-0ee457aa0410"
EVENT = "af619002-fb80-42d2-b745-0ee457aa0410"
CARDS = ("杠铃硬拉", "战绳训练", "杠铃上举")
PINX_CARDS = ("高位下拉", "坐姿划船", "绳索面拉", "龙门架夹胸", "绳索下压", "拉索弯举", "单臂侧平举")


def describe(packet):
    if len(packet) != 5:
        raise ValueError("数据包长度错误")
    version, direction, before, after, seq = packet
    if version == 3:
        if direction != 3 or before > 50 or after != 0:
            raise ValueError("阻力预设数据错误")
        return f"#{seq:03d} 手机预设 {before / 10:.1f} kg · 仅记录"
    cards = {1: CARDS, 2: PINX_CARDS}.get(version)
    if not cards or direction not in (1, 2) or max(before, after) >= len(cards):
        raise ValueError("未知版本、方向或卡号")
    step = 1 if direction == 1 else -1
    if (before + step) % len(cards) != after:
        raise ValueError("卡号与方向不符")
    return (f"#{seq:03d} {'左滑' if direction == 1 else '右滑'}  "
            f"{before + 1:02d} {cards[before]} → {after + 1:02d} {cards[after]}")


def log(message):
    print(f"[{datetime.now().astimezone().isoformat(timespec='milliseconds')}] {message}", flush=True)


def serve(adapter):
    import dbus
    import dbus.service
    from dbus.mainloop.glib import DBusGMainLoop
    from gi.repository import GLib
    import signal

    DBusGMainLoop(set_as_default=True)
    bus = dbus.SystemBus()
    bluez = "org.bluez"
    props = "org.freedesktop.DBus.Properties"
    om = "org.freedesktop.DBus.ObjectManager"
    gatt = bluez + ".GattManager1"
    advmgr = bluez + ".LEAdvertisingManager1"
    gs, gc, ad = [bluez + "." + x for x in ("GattService1", "GattCharacteristic1", "LEAdvertisement1")]
    app = "/org/fitnessdeck/app"
    svc, char, adv = app + "/service0", app + "/service0/char0", "/org/fitnessdeck/advert"
    objects = dbus.Interface(bus.get_object(bluez, "/"), om).GetManagedObjects()
    choices = [str(p) for p, ifaces in objects.items() if gatt in ifaces and advmgr in ifaces
               and (not adapter or str(p).split("/")[-1] == adapter)]
    if not choices:
        raise RuntimeError("未找到兼有 GATT 服务和 LE 广播能力的适配器。请检查 bluetoothctl list、rfkill 和板载蓝牙驱动。")
    device = bus.get_object(bluez, choices[0])
    if not dbus.Interface(device, props).Get(bluez + ".Adapter1", "Powered"):
        raise RuntimeError("蓝牙未开启。请先运行 bluetoothctl power on。")

    class Properties(dbus.service.Object):
        @dbus.service.method(props, in_signature="s", out_signature="a{sv}")
        def GetAll(self, interface):
            if interface != self.iface:
                raise dbus.exceptions.DBusException("未知接口", name="org.freedesktop.DBus.Error.InvalidArgs")
            return self.values

    class Service(Properties):
        iface = gs
        values = {"UUID": SERVICE, "Primary": dbus.Boolean(True)}

    class Characteristic(Properties):
        preset_tenths = None
        iface = gc
        values = {"Service": dbus.ObjectPath(svc), "UUID": EVENT,
                  "Flags": dbus.Array(["write"], signature="s")}

        @dbus.service.method(gc, in_signature="aya{sv}", out_signature="")
        def WriteValue(self, value, options):
            try:
                if options.get("offset", 0):
                    raise ValueError("不支持分段写入")
                packet = bytes(value)
                message = describe(packet)
                if packet[0] == 3:
                    self.preset_tenths = packet[2]
            except ValueError as exc:
                raise dbus.exceptions.DBusException(str(exc), name=bluez + ".Error.Failed")
            peer = str(options.get("device", "手机")).split("/")[-1]
            log(f"{peer}  {message}")

    class App(dbus.service.Object):
        @dbus.service.method(om, out_signature="a{oa{sa{sv}}}")
        def GetManagedObjects(self):
            return {svc: {gs: Service.values}, char: {gc: Characteristic.values}}

    class Advertisement(Properties):
        iface = ad
        values = {"Type": "peripheral", "ServiceUUIDs": dbus.Array([SERVICE], signature="s"),
                  "LocalName": "FitDeck"}

        @dbus.service.method(ad)
        def Release(self):
            log("蓝牙广播已释放")

    # 保持导出的对象存活，异步注册以便 BlueZ 能回调读取对象树。
    exported = (App(bus, app), Service(bus, svc), Characteristic(bus, char), Advertisement(bus, adv))
    loop = GLib.MainLoop()
    gm, am = dbus.Interface(device, gatt), dbus.Interface(device, advmgr)
    active = set()
    errors = []

    def failed(error):
        errors.append(str(error))
        loop.quit()

    def ready():
        active.add("adv")
        log(f"FitDeck 就绪（{choices[0]}），请在 App 点击「连接板子」。Ctrl+C 退出。")

    def registered():
        active.add("app")
        am.RegisterAdvertisement(adv, {}, reply_handler=ready, error_handler=failed)

    def stop(*_):
        loop.quit()
        return False

    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, stop)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, stop)
    gm.RegisterApplication(app, {}, reply_handler=registered, error_handler=failed)
    try:
        loop.run()
    finally:
        if "adv" in active:
            am.UnregisterAdvertisement(adv)
        if "app" in active:
            gm.UnregisterApplication(app)
    if errors:
        raise RuntimeError(errors[0])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adapter", help="指定适配器，例如 hci0")
    args = parser.parse_args()
    try:
        serve(args.adapter)
    except Exception as err:
        log(f"启动或运行失败：{err}。请检查 bluez、python3-dbus、python3-gi 及 bluetooth 服务。")
        sys.exit(1)
