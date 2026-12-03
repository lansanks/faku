import unittest
from struct import pack
from bridge_state import State, PROBE, frame


def event(addr, value):
    return frame(pack('>BHH', 0x41, addr, value))


class BridgeTest(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.s = State(lambda: self.now)

    def test_real_probe_and_link_timeout(self):
        self.assertEqual(frame(PROBE[3:-2]), PROBE)
        reply = bytes.fromhex('AABB0403FF4100AABB0B03205000020000000035DD')
        self.assertFalse(self.s.feed(reply[:12]))
        self.assertFalse(self.s.online)
        self.assertFalse(self.s.feed(reply[12:]))
        self.assertTrue(self.s.online)
        self.now = 3
        self.assertFalse(self.s.online)

    def test_knob_and_simulated_assist(self):
        self.assertTrue(self.s.feed(event(0x2050, 50)))
        self.assertTrue(self.s.feed(event(0x2051, 1)))
        self.assertFalse(self.s.feed(event(0x2051, 1)))
        self.assertTrue(self.s.demo_assist(5))
        self.assertEqual(self.s.snapshot(), b'S,3,1,50,45,5,0')
        self.assertEqual(self.s.display(), frame(pack('>BHHHH', 0x10, 0x2052, 45, 1, 50)))

    def test_vendor_double_click_long_frame(self):
        body = b'\x41' + pack('>HH', 0x2051, 1) * 2 + pack('>HH', 0xffff, 0) * 6
        packet = frame(body)
        self.assertEqual(packet[2], 0x23)
        self.assertFalse(self.s.feed(packet[:21]))
        self.assertTrue(self.s.feed(packet[21:]))
        self.assertEqual((self.s.mode, self.s.seq), (1, 1))
        self.assertFalse(self.s.feed(packet))
        self.now = 1
        self.assertTrue(self.s.feed(packet))
        self.assertEqual((self.s.mode, self.s.seq), (0, 2))

    def test_page_probe_requires_explicit_mode(self):
        packet = event(0xffff, 0x5a03)
        self.assertFalse(self.s.feed(packet))
        probe = State(lambda: self.now, page_probe=True)
        self.assertTrue(probe.feed(packet))
        self.assertEqual(probe.snapshot(), b'S,1,0,15,15,0,0')
        self.assertFalse(probe.feed(event(0xffff, 0x5a05)))

    def test_compact_display_word_order(self):
        import json
        from pathlib import Path
        map_file = Path(__file__).parent / 'innox-240-design-compact' / 'tile_map.json'
        if not map_file.exists():
            self.skipTest('run make_compact_screen.py to generate tile_map.json first')
        tiles = json.loads(map_file.read_text())
        for mode, target, current in ((0, 5, 5), (1, 50, 50), (1, 50, 45), (0, 5, 5)):
            self.s.update(mode, target, current)
            body = pack('>BH10H', 0x10, 0x2052, current, mode, target, *(row[target] for row in tiles))
            self.assertEqual(self.s.display(tiles), frame(body))

    def test_selector_direct_motion_wrap_and_reconnect(self):
        from bridge_state import SELECTOR
        s = State(lambda: self.now, selector_input=True)
        def sample(index):
            return s.feed(frame(pack('>BHHH', 3, SELECTOR, 1, index)))
        self.assertFalse(sample(15))
        self.assertTrue(sample(0))
        self.assertEqual(s.target, 6)
        self.assertTrue(sample(15))
        self.assertEqual(s.target, 5)
        self.assertTrue(s.feed(event(0x2051, 1)))
        self.assertEqual((s.target, s.mode), (5, 1))
        self.now = 1
        self.assertFalse(sample(4))
        s.update(1, 50, 50)
        self.assertFalse(sample(5))
        self.assertEqual(s.target, 50)

    def test_fitdeck_packets_match_repository_contract(self):
        from bridge_state import describe_packet
        self.assertEqual(describe_packet(bytes((3, 3, 15, 0, 1)))[1], 15)
        self.assertIsNone(describe_packet(bytes((2, 1, 0, 1, 1)))[1])
        self.assertIn('高位下拉', describe_packet(bytes((2, 1, 0, 1, 1)))[0])
        for bad in (bytes((3, 3, 51, 0, 1)), bytes((3, 1, 15, 0, 1)), bytes((2, 1, 0, 2, 1)),
                    bytes((9, 1, 0, 1, 1)), bytes((3, 3, 15, 0))):
            with self.assertRaises(ValueError):
                describe_packet(bad)

    def test_preset_from_phone_updates_shared_state(self):
        from bridge_state import describe_packet
        _, preset = describe_packet(bytes((3, 3, 42, 0, 7)))
        self.assertTrue(self.s.update(self.s.mode, preset, preset))
        self.assertEqual(self.s.snapshot(), b'S,1,0,42,42,0,0')

    def test_bad_events_and_mtu(self):
        self.assertFalse(self.s.feed(event(0x2050, 51) + event(0x2051, 0) + event(0x7000,1)))
        bad = event(0x2050, 15)
        self.assertFalse(self.s.feed(bad[:-1] + bytes((bad[-1] ^ 1,))))
        self.assertTrue(self.s.feed(bad))
        self.s.seq = 65535
        self.assertLessEqual(len(self.s.snapshot()), 20)
        with self.assertRaises(ValueError):
            self.s.demo_assist(5)

if __name__ == '__main__':
    unittest.main()
