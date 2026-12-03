from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from phone_owner import PhoneOwner


class Binding(TestCase):
    def test_requires_passkey_then_bond_and_persists(self):
        with TemporaryDirectory() as temp:
            file = Path(temp) / "pinx/motor-phone"
            owner = PhoneOwner(file)
            phone = dict(Address="AA:BB:CC:DD:EE:00", Paired=True, Connected=True)
            self.assertFalse(owner.paired("a", phone))
            owner.displayed("a")
            self.assertFalse(owner.paired("b", phone))
            self.assertFalse(owner.paired("a", dict(phone, Paired=False)))
            self.assertTrue(owner.paired("a", phone))
            again = PhoneOwner(file)
            self.assertTrue(again.allows(phone))
            self.assertFalse(again.allows(dict(phone, Paired=False)))
            self.assertFalse(again.allows(dict(phone, Connected=False)))
            self.assertFalse(again.allows(dict(phone, Address="AA:BB:CC:DD:EE:01")))
            with self.assertRaises(ValueError):
                again.displayed("b")

    def test_expired_enrollment(self):
        with TemporaryDirectory() as temp:
            owner = PhoneOwner(Path(temp) / "owner")
            with patch("phone_owner.time.monotonic", side_effect=[1, 122]):
                owner.displayed("a")
                self.assertFalse(owner.paired("a", dict(Paired=True)))
