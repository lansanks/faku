#!/usr/bin/env python3
"""前台 BLE 外设：手机写入一个短数据包，当前终端打印一行。"""
import argparse
from datetime import datetime
import sys

SERVICE = "af619001-fb80-42d2-b745-0ee457aa0410"
EVENT = "af619002-fb80-42d2-b745-0ee457aa0410"
MOTOR = "af619003-fb80-42d2-b745-0ee457aa0410"
PAIR_CHECK = "af619004-fb80-42d2-b745-0ee457aa0410"
SHARED_STATE = "af619005-fb80-42d2-b745-0ee457aa0410"
SHARED_CONTROL = "af619006-fb80-42d2-b745-0ee457aa0410"
SHARED_MOTION = "af619007-fb80-42d2-b745-0ee457aa0410"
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


def reset_phone_binding(adapter):
    """仅供板端停机维护：先移除蓝牙配对，再清 PINX 的授权记录。"""
    from phone_owner import PhoneOwner
    owner = PhoneOwner()
    if not owner.address:
        print("当前用户没有 PINX 手机绑定记录，未改动蓝牙配对。")
        return
    print("请确认台架和旧程序已停止、手机已断开；用原来运行台架的用户执行。")
    try:
        answer = input(f"只清除旧手机 {owner.address} 的板端绑定，输入 y 确认 [y/N]：")
    except (EOFError, KeyboardInterrupt):
        answer = ""
    if answer.strip().lower() != "y":
        print("\n已取消，未改动绑定。")
        return

    def check_record():
        if PhoneOwner(owner.file).address != owner.address:
            raise RuntimeError("手机绑定记录已变化，未删除当前记录，请核对后重试")

    check_record()
    import dbus
    bluez = "org.bluez"
    adapter_iface, device_iface = bluez + ".Adapter1", bluez + ".Device1"
    bus = dbus.SystemBus()
    manager = dbus.Interface(bus.get_object(bluez, "/"), "org.freedesktop.DBus.ObjectManager")
    objects = manager.GetManagedObjects(timeout=5)
    choices = [path for path, ifaces in objects.items() if adapter_iface in ifaces
               and (not adapter or str(path).rsplit("/", 1)[-1] == adapter)]
    if not choices:
        raise RuntimeError("没有找到指定的蓝牙适配器，请检查 bluetoothctl list")
    if len(choices) != 1:
        raise RuntimeError("有多个蓝牙适配器，请用 --adapter 指定原台架程序使用的适配器")
    adapter_path = choices[0]
    if not objects[adapter_path][adapter_iface].get("Powered"):
        raise RuntimeError("蓝牙适配器未开启，未改动绑定；请先在板上开启蓝牙")

    devices = []
    paired_elsewhere = False
    for path, ifaces in objects.items():
        identity = ifaces.get(device_iface, {})
        if str(identity.get("Address", "")).upper() != owner.address:
            continue
        if identity.get("Adapter") == adapter_path:
            devices.append((path, identity))
        elif identity.get("Paired") or identity.get("Bonded"):
            paired_elsewhere = True
    if len(devices) > 1:
        raise RuntimeError("旧手机匹配到多个设备，未改动绑定")
    if paired_elsewhere and not any(d.get("Paired") or d.get("Bonded") for _, d in devices):
        raise RuntimeError("旧手机仍配对在另一适配器上，请核对 --adapter")
    if devices:
        path, identity = devices[0]
        if identity.get("Connected"):
            raise RuntimeError("旧手机仍连接，请断开 App 或暂时关闭手机蓝牙，再重试")
        try:
            dbus.Interface(bus.get_object(bluez, adapter_path), adapter_iface).RemoveDevice(path, timeout=5)
        except Exception as exc:
            raise RuntimeError(f"蓝牙配对移除未确认，板端记录保留：{exc}") from exc
    else:
        print("所选适配器已没有这部手机，仅清理 PINX 本地记录。")

    check_record()
    owner.file.unlink()
    print("旧手机板端绑定已清除。若手机系统仍保存 FitDeck 配对，请先在手机上「忘记」再从 App 绑定。")


def serve(adapter, cards_only=False, port="/dev/ttyUSB0", *, shared=None, on_ready=None, stop_event=None):
    import dbus
    import dbus.service
    from dbus.mainloop.glib import DBusGMainLoop
    from gi.repository import GLib
    import signal
    controller = None
    owner = None
    motion = getattr(shared, "phone_motion", None)
    if shared is not None or not cards_only:
        from phone_owner import PhoneOwner
        owner = PhoneOwner()
    if shared is None and not cards_only:
        from motor_session import MotorSession
        controller = MotorSession(port, log)
    motor_path = None
    shared_path = None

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
    bluez_sender = bus.get_name_owner(bluez)

    def identity_of(path):
        return dbus.Interface(bus.get_object(bluez, path), props).GetAll(bluez + ".Device1", timeout=2)

    def peer_path(options, sender):
        if sender != bluez_sender:
            raise dbus.exceptions.DBusException("仅接受蓝牙服务转交的请求", name=bluez + ".Error.NotAuthorized")
        path = str(options.get("device", ""))
        if not path.startswith(choices[0] + "/dev_"):
            raise dbus.exceptions.DBusException("缺少设备身份", name=bluez + ".Error.NotAuthorized")
        return path

    def require_owner(identity):
        if not owner.allows(identity):
            raise dbus.exceptions.DBusException("不是本机绑定的手机", name=bluez + ".Error.NotAuthorized")

    def bind_phone(path, identity):
        if owner.paired(path, identity):
            log("调试手机绑定成功，以后直接连接即可。")
            if restore_pairable:
                adapter_props.Set(bluez + ".Adapter1", "Pairable", dbus.Boolean(False))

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
            tree = {svc: {gs: Service.values}, char: {gc: Characteristic.values}}
            if controller:
                tree[svc + "/char1"] = {gc: MotorCharacteristic.values}
            if owner:
                tree[svc + "/char2"] = {gc: PairCheck.values}
            if shared is not None:
                tree[svc + "/char3"] = {gc: SharedState.values}
                tree[svc + "/char4"] = {gc: SharedControl.values}
            if motion is not None:
                tree[svc + "/char5"] = {gc: SharedMotion.values}
            return tree

    class PairCheck(Properties):
        iface = gc
        values = {"Service": dbus.ObjectPath(svc), "UUID": PAIR_CHECK,
                  "Flags": dbus.Array(["encrypt-authenticated-read"], signature="s")}

        @dbus.service.method(gc, in_signature="a{sv}", out_signature="ay", sender_keyword="sender")
        def ReadValue(self, options, sender=None):
            # 仅触发系统配对，无论配对多久都不缓存或重放电机启动指令。
            if shared is not None:
                path = peer_path(options, sender)
                identity = identity_of(path)
                # 配对信号与鉴权读取可能先后到达；两条路径都要求完成本次配对。
                if str(path) in owner.candidates:
                    bind_phone(path, identity)
                require_owner(identity)
            return dbus.Array([1], signature="y")

    class MotorCharacteristic(Properties):
        iface = gc
        values = {"Service": dbus.ObjectPath(svc), "UUID": MOTOR,
                  "Flags": dbus.Array(["encrypt-authenticated-write"], signature="s")}

        @dbus.service.method(gc, in_signature="aya{sv}", out_signature="", sender_keyword="sender")
        def WriteValue(self, value, options, sender=None):
            nonlocal motor_path
            path = peer_path(options, sender)
            require_owner(identity_of(path))
            try:
                if options.get("offset", 0):
                    raise ValueError("不支持分段控制包")
                controller.command(bytes(value))
                motor_path = path
            except ValueError as exc:
                controller.halt(wait=False)
                log(f"调试写入拒绝：{exc}")
                raise dbus.exceptions.DBusException(str(exc), name=bluez + ".Error.Failed")

    class SharedState(Properties):
        iface = gc
        values = {"Service": dbus.ObjectPath(svc), "UUID": SHARED_STATE,
                  "Flags": dbus.Array(["read"], signature="s")}

        @dbus.service.method(gc, in_signature="a{sv}", out_signature="ay")
        def ReadValue(self, options):
            return dbus.ByteArray(shared.phone_snapshot()[int(options.get("offset", 0)):])

    class SharedControl(Properties):
        iface = gc
        values = {"Service": dbus.ObjectPath(svc), "UUID": SHARED_CONTROL,
                  "Flags": dbus.Array(["encrypt-authenticated-write"], signature="s")}

        @dbus.service.method(gc, in_signature="aya{sv}", out_signature="", sender_keyword="sender")
        def WriteValue(self, value, options, sender=None):
            nonlocal shared_path
            path = peer_path(options, sender)
            require_owner(identity_of(path))
            try:
                if options.get("offset", 0) or options.get("prepare-authorize"):
                    raise ValueError("不支持分段同步控制包")
                shared.phone_command(bytes(value))
                shared_path = path
            except ValueError as exc:
                log(f"同步写入未采纳：{exc}")
                raise dbus.exceptions.DBusException(str(exc), name=bluez + ".Error.Failed")

    class SharedMotion(Properties):
        iface = gc
        values = {"Service": dbus.ObjectPath(svc), "UUID": SHARED_MOTION,
                  "Flags": dbus.Array(["read"], signature="s")}

        @dbus.service.method(gc, in_signature="a{sv}", out_signature="ay")
        def ReadValue(self, options):
            return dbus.ByteArray(motion()[int(options.get("offset", 0)):])

    class Advertisement(Properties):
        iface = ad
        values = {"Type": "peripheral", "ServiceUUIDs": dbus.Array([SERVICE], signature="s"),
                  "LocalName": "FitDeck"}

        @dbus.service.method(ad)
        def Release(self):
            log("蓝牙广播已释放")
            if shared is not None:
                active.discard("adv")
                failed("FitDeck 广播被释放")

    agent_iface = bluez + ".Agent1"
    agent_path = "/org/fitnessdeck/pairing"
    class PairingAgent(dbus.service.Object):
        @dbus.service.method(agent_iface, in_signature="ouq", out_signature="", sender_keyword="sender")
        def DisplayPasskey(self, path, passkey, entered, sender=None):
            if (sender != bluez_sender or not str(path).startswith(choices[0] + "/dev_")
                    or owner.address):
                raise dbus.exceptions.DBusException("拒绝绑定", name=bluez + ".Error.Rejected")
            owner.displayed(path)
            if not entered:
                log(f"仅在你正在绑定的手机上输入配对码：{int(passkey):06d}。不要分享此码。")

        @dbus.service.method(agent_iface, in_signature="", out_signature="", sender_keyword="sender")
        def Cancel(self, sender=None):
            if sender == bluez_sender:
                owner.candidates.clear()

        @dbus.service.method(agent_iface, in_signature="", out_signature="")
        def Release(self):
            pass

    # 保持导出的对象存活，异步注册以便 BlueZ 能回调读取对象树。
    exported = (App(bus, app), Service(bus, svc), Characteristic(bus, char), Advertisement(bus, adv))
    if controller:
        exported += (MotorCharacteristic(bus, svc + "/char1"),)
    if shared is not None:
        exported += (SharedState(bus, svc + "/char3"), SharedControl(bus, svc + "/char4"))
    if motion is not None:
        exported += (SharedMotion(bus, svc + "/char5"),)
    if owner:
        exported += (PairCheck(bus, svc + "/char2"),)

        def link_changed(iface, changes, invalidated, path=None):
            if iface != bluez + ".Device1" or not str(path).startswith(choices[0] + "/dev_"):
                return
            if any(k in invalidated or k in changes and not changes[k] for k in ("Connected", "Paired")):
                if str(path) == motor_path and controller:
                    controller.halt(wait=False)
                if str(path) == shared_path and shared is not None:
                    shared.drop_phone()
            if "Connected" in changes and not changes["Connected"]:
                owner.candidates.pop(str(path), None)
            if changes.get("Paired") and str(path) in owner.candidates:
                try:
                    bind_phone(path, identity_of(path))
                except Exception as exc:
                    log(f"绑定失败，电机控制未开放：{exc}")
        bus.add_signal_receiver(link_changed, signal_name="PropertiesChanged", dbus_interface=props,
                                bus_name=bluez, path_keyword="path")
    loop = GLib.MainLoop()
    gm, am = dbus.Interface(device, gatt), dbus.Interface(device, advmgr)
    active = set()
    errors = []

    def failed(error):
        errors.append(str(error))
        if shared is not None:
            shared.stop("手机 BLE 服务异常")
        loop.quit()

    def ready():
        active.add("adv")
        log(f"FitDeck 就绪（{choices[0]}），请在 App 点击「连接设备」。Ctrl+C 退出。")
        if owner and not owner.address:
            log("首次电机调试时请保持此终端打开，手机会提示蓝牙配对。")
        if on_ready:
            on_ready()

    def registered():
        active.add("app")
        am.RegisterAdvertisement(adv, {}, reply_handler=ready, error_handler=failed)

    def stop(*_):
        if controller:
            controller.halt(wait=False)
        loop.quit()
        return False

    if stop_event is None:
        for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, stop)
    else:
        GLib.timeout_add(50, lambda: stop() if stop_event.is_set() else True)
        bus.call_on_disconnection(lambda _: failed("系统 D-Bus 已断开"))
        bus.add_signal_receiver(lambda name, old, new: failed("BlueZ 已退出") if old == bluez_sender else None,
                                signal_name="NameOwnerChanged", dbus_interface="org.freedesktop.DBus",
                                bus_name="org.freedesktop.DBus", arg0=bluez)
    agent_manager = None
    restore_pairable = False
    try:
        if owner and not owner.address:
            exported += (PairingAgent(bus, agent_path),)
            manager = dbus.Interface(bus.get_object(bluez, "/org/bluez"), bluez + ".AgentManager1")
            adapter_props = dbus.Interface(device, props)
            restore_pairable = not adapter_props.Get(bluez + ".Adapter1", "Pairable")
            manager.RegisterAgent(agent_path, "DisplayOnly")
            agent_manager = manager
            manager.RequestDefaultAgent(agent_path)
            adapter_props.Set(bluez + ".Adapter1", "Pairable", dbus.Boolean(True))
        gm.RegisterApplication(app, {}, reply_handler=registered, error_handler=failed)
        loop.run()
    finally:
        if shared is not None:
            shared.drop_phone()
        if controller:
            controller.halt()
        # 对象归当前 D-Bus 连接所有，进程关闭时 BlueZ 也会释放。单项注销繁忙不能跳过后续清理。
        def cleanup(label, fn, *args):
            try:
                fn(*args)
            except dbus.exceptions.DBusException as exc:
                log(f"退出清理（{label}）：{exc.get_dbus_name()}")
        if "adv" in active:
            cleanup("广播", am.UnregisterAdvertisement, adv)
        if "app" in active:
            cleanup("服务", gm.UnregisterApplication, app)
        if agent_manager:
            if restore_pairable:
                cleanup("恢复配对开关", adapter_props.Set, bluez + ".Adapter1", "Pairable", dbus.Boolean(False))
            cleanup("配对代理", agent_manager.UnregisterAgent, agent_path)
    if errors:
        raise RuntimeError(errors[0])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adapter", help="指定适配器，例如 hci0")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--cards-only", action="store_true", help="只提供翻页日志，不开放电机调试或配对")
    mode.add_argument("--reset-phone-binding", action="store_true", help="停机后确认清除旧手机绑定，不启动服务或电机")
    parser.add_argument("--port", default="/dev/ttyUSB0")
    args = parser.parse_args(argv)
    try:
        if args.reset_phone_binding:
            reset_phone_binding(args.adapter)
        else:
            serve(args.adapter, args.cards_only, args.port)
    except Exception as err:
        if args.reset_phone_binding:
            print(f"解绑未完成：{err}", file=sys.stderr)
        else:
            log(f"启动或运行失败：{err}。请检查 bluez、python3-dbus、python3-gi 及 bluetooth 服务。")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
