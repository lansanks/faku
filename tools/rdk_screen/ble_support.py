"""Minimal BlueZ D-Bus objects for the read-only bridge."""
import dbus
import dbus.service

BLUEZ = 'org.bluez'
PROP = 'org.freedesktop.DBus.Properties'
OM = 'org.freedesktop.DBus.ObjectManager'
AD = 'org.bluez.LEAdvertisement1'
SERVICE = 'org.bluez.GattService1'
CHAR = 'org.bluez.GattCharacteristic1'


class Object(dbus.service.Object):
    def __init__(self, bus, path, interface, props):
        super().__init__(bus, path)
        self.path, self.interface, self.props = path, interface, props

    @dbus.service.method(PROP, in_signature='s', out_signature='a{sv}')
    def GetAll(self, interface):
        return self.props if interface == self.interface else {}


class Advertisement(Object):
    @dbus.service.method(AD, in_signature='', out_signature='')
    def Release(self):
        pass
