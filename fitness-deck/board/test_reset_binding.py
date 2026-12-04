from contextlib import redirect_stderr, redirect_stdout
import io
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, call, patch

from fitness_board import main


class ResetBinding(TestCase):
    adapter = "/org/bluez/hci0"
    second = "/org/bluez/hci1"
    address = "AA:BB:CC:DD:EE:FF"
    adapter_iface = "org.bluez.Adapter1"
    device_iface = "org.bluez.Device1"

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.record = self.home / ".config/pinx/motor-phone"
        self.record.parent.mkdir(parents=True)
        self.record.write_text(self.address + "\n")
        self.phone = self.adapter + "/dev_AA_BB_CC_DD_EE_FF"
        self.devices = {self.adapter: {self.adapter_iface: {"Powered": True}}}
        self.manager = Mock()
        self.manager.GetManagedObjects.return_value = self.devices
        self.remove = Mock()
        self.bus = Mock()
        self.bus.get_object.side_effect = lambda service, path: path
        self.bluez = SimpleNamespace(SystemBus=Mock(return_value=self.bus),
                                     Interface=Mock(side_effect=self.interface))

    def interface(self, path, interface):
        if path == "/" and interface == "org.freedesktop.DBus.ObjectManager":
            return self.manager
        if path == self.adapter and interface == self.adapter_iface:
            return SimpleNamespace(RemoveDevice=self.remove)
        raise AssertionError(f"意外的 D-Bus 目标：{path} {interface}")

    def add_phone(self, adapter, address=None, *, connected=False, paired=True):
        address = address or self.address
        path = adapter + "/dev_" + address.replace(":", "_").upper()
        self.devices[path] = {self.device_iface: {
            "Adapter": adapter, "Address": address, "Connected": connected, "Paired": paired}}

    def run_reset(self, *args, answer="y"):
        output, errors = io.StringIO(), io.StringIO()
        with patch("phone_owner.Path.home", return_value=self.home), \
                patch.dict(sys.modules, {"dbus": self.bluez}), patch("fitness_board.serve") as server, \
                patch("builtins.input", return_value=answer,
                      side_effect=answer if isinstance(answer, BaseException) else None) as confirm, \
                redirect_stdout(output), redirect_stderr(errors):
            code = main(["--reset-phone-binding", *args])
        server.assert_not_called()
        return code, output.getvalue() + errors.getvalue(), confirm

    def test_no_record_does_not_touch_bluez(self):
        self.record.unlink()
        code, text, confirm = self.run_reset()
        self.assertEqual(code, 0)
        self.assertIn("没有 PINX 手机绑定记录", text)
        confirm.assert_not_called()
        self.bluez.SystemBus.assert_not_called()

    def test_cancel_does_not_touch_bluez(self):
        for answer in ("", "n", EOFError(), KeyboardInterrupt()):
            with self.subTest(answer=answer):
                code, text, _ = self.run_reset(answer=answer)
                self.assertEqual(code, 0)
                self.assertIn("已取消", text)
                self.assertTrue(self.record.exists())
                self.bluez.SystemBus.assert_not_called()

    def test_only_removes_recorded_phone_on_selected_adapter(self):
        self.devices[self.second] = {self.adapter_iface: {}}
        self.add_phone(self.second)
        self.add_phone(self.adapter, "AA:BB:CC:DD:EE:00", connected=True)
        self.add_phone(self.adapter, self.address.lower())
        self.remove.side_effect = lambda *_args, **_kw: self.assertTrue(self.record.exists())
        code, text, confirm = self.run_reset("--adapter", "hci0")
        self.assertEqual(code, 0)
        self.assertIn("旧手机板端绑定已清除", text)
        self.assertIn(self.address, confirm.call_args.args[0])
        self.assertEqual(self.bus.get_object.call_args_list,
                         [call("org.bluez", "/"), call("org.bluez", self.adapter)])
        self.remove.assert_called_once_with(self.phone, timeout=5)
        self.assertFalse(self.record.exists())

    def test_stale_local_record_only(self):
        self.add_phone(self.adapter, "AA:BB:CC:DD:EE:00")
        code, text, _ = self.run_reset()
        self.assertEqual(code, 0)
        self.assertIn("仅清理 PINX 本地记录", text)
        self.remove.assert_not_called()
        self.assertFalse(self.record.exists())

    def test_connected_old_phone_is_not_removed(self):
        self.add_phone(self.adapter, connected=True)
        code, text, _ = self.run_reset()
        self.assertEqual(code, 1)
        self.assertIn("仍连接", text)
        self.remove.assert_not_called()
        self.assertTrue(self.record.exists())

    def test_remove_failure_preserves_record(self):
        self.add_phone(self.adapter)
        self.remove.side_effect = TimeoutError("蓝牙操作超时")
        code, text, _ = self.run_reset()
        self.assertEqual(code, 1)
        self.assertIn("板端记录保留", text)
        self.assertEqual(self.record.read_text().strip(), self.address)

    def test_unavailable_bluez_preserves_record(self):
        self.manager.GetManagedObjects.side_effect = OSError("系统蓝牙服务不可用")
        code, text, _ = self.run_reset()
        self.assertEqual(code, 1)
        self.assertIn("蓝牙服务不可用", text)
        self.remove.assert_not_called()
        self.assertTrue(self.record.exists())

    def test_unpowered_adapter_preserves_record(self):
        self.devices[self.adapter][self.adapter_iface]["Powered"] = False
        code, text, _ = self.run_reset()
        self.assertEqual(code, 1)
        self.assertIn("蓝牙适配器未开启", text)
        self.remove.assert_not_called()
        self.assertTrue(self.record.exists())

    def test_missing_or_wrong_adapter_preserves_record(self):
        self.devices[self.second] = {self.adapter_iface: {}}
        self.add_phone(self.second)
        self.add_phone(self.adapter, paired=False)
        for args, message in (((), "有多个蓝牙适配器"), (("--adapter", "hci0"), "另一适配器"),
                              (("--adapter", "hci2"), "没有找到指定的蓝牙适配器")):
            with self.subTest(args=args):
                code, text, _ = self.run_reset(*args)
                self.assertEqual(code, 1)
                self.assertIn(message, text)
                self.remove.assert_not_called()
                self.assertTrue(self.record.exists())

    def test_invalid_record_does_not_touch_bluez(self):
        self.record.write_text("不是设备地址\n")
        code, text, confirm = self.run_reset()
        self.assertEqual(code, 1)
        self.assertIn("手机身份记录无效", text)
        confirm.assert_not_called()
        self.bluez.SystemBus.assert_not_called()
        self.assertTrue(self.record.exists())

    def test_concurrent_change_does_not_delete_new_record(self):
        self.add_phone(self.adapter)
        current = "AA:BB:CC:DD:EE:01\n"
        self.remove.side_effect = lambda *_args, **_kw: self.record.write_text(current)
        code, text, _ = self.run_reset()
        self.assertEqual(code, 1)
        self.assertIn("记录已变化", text)
        self.assertEqual(self.record.read_text(), current)
