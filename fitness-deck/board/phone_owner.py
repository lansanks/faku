"""首次绑定必须在手机输入 SSH 终端显示的蓝牙配对码。"""
import re
import time
from pathlib import Path


class PhoneOwner:
    def __init__(self, filename=None):
        self.file = Path(filename) if filename is not None else Path.home() / ".config/pinx/motor-phone"
        self.candidates = {}
        try:
            self.address = self.normal(self.file.read_text().strip())
        except FileNotFoundError:
            self.address = None

    @staticmethod
    def normal(address):
        if not re.fullmatch(r"(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}", str(address)):
            raise ValueError("手机身份记录无效")
        return str(address).upper()

    def displayed(self, path):
        if self.address:
            raise ValueError("已有绑定手机")
        self.candidates[str(path)] = time.monotonic() + 120

    def paired(self, path, identity):
        if (self.address or not identity.get("Paired") or
                self.candidates.pop(str(path), 0) <= time.monotonic()):
            return False
        address = self.normal(identity["Address"])
        self.file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        # 排他创建：不会悄悄覆盖另一进程已绑定的手机。
        with self.file.open("x") as out:
            out.write(address + "\n")
        self.address = address
        self.candidates.clear()
        return True

    def allows(self, identity):
        return bool(self.address and identity.get("Paired") and identity.get("Connected")
                    and str(identity.get("Address", "")).upper() == self.address)
