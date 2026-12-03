"""Shared simulation state and LT268B UART codec. No actuator access."""
import struct
import time

HEADER = b'\xaa\xbb'
TARGET, TOGGLE = 0x2050, 0x2051
DISPLAY = 0x2052
PROBE = bytes.fromhex('AA BB 07 03 20 50 00 02 EA 10')


def crc(data):
    value = 65535
    for byte in data:
        value ^= byte
        for _ in range(8):
            value = (value >> 1) ^ (0xa001 if value & 1 else 0)
    return value


def frame(body):
    return HEADER + bytes((len(body)+2,)) + body + struct.pack('<H', crc(body))


class Decoder:
    def __init__(self):
        self.buf = bytearray()

    def feed(self, data):
        self.buf.extend(data)
        while self.buf:
            start = self.buf.find(HEADER)
            if start < 0:
                self.buf[:] = HEADER[:1] if self.buf.endswith(HEADER[:1]) else b''
                return
            del self.buf[:start]
            if len(self.buf) < 3:
                return
            size = self.buf[2]
            if size not in (4, 7, 9, 11, 0x23):
                del self.buf[0]
                continue
            end = size + 3
            if len(self.buf) < end:
                return
            body = bytes(self.buf[3:end-2])
            if crc(body) != int.from_bytes(self.buf[end-2:end], 'little'):
                del self.buf[0]
                continue
            del self.buf[:end]
            yield body


SELECTOR = 0x205c  # beyond 0x2055–0x205b display tiles
SELECTOR_COUNT = 16

FITDECK_SERVICE = 'af619001-fb80-42d2-b745-0ee457aa0410'
FITDECK_EVENT = 'af619002-fb80-42d2-b745-0ee457aa0410'
CARDS = ('杠铃硬拉', '战绳训练', '杠铃上举')
PINX_CARDS = ('高位下拉', '坐姿划船', '绳索面拉', '龙门架夹胸', '绳索下压', '拉索弯举', '单臂侧平举')


def describe_packet(packet):
    """Mirror the repository board contract: v1/v2 card swipes, v3 resistance preset."""
    if len(packet) != 5:
        raise ValueError('数据包长度错误')
    version, direction, before, after, seq = packet
    if version == 3:
        if direction != 3 or before > 50 or after != 0:
            raise ValueError('阻力预设数据错误')
        return f'#{seq:03d} 手机预设 {before / 10:.1f} kg · 仅记录', before
    cards = {1: CARDS, 2: PINX_CARDS}.get(version)
    if not cards or direction not in (1, 2) or max(before, after) >= len(cards):
        raise ValueError('未知版本、方向或卡号')
    step = 1 if direction == 1 else -1
    if (before + step) % len(cards) != after:
        raise ValueError('卡号与方向不符')
    return (f'#{seq:03d} {"左滑" if direction == 1 else "右滑"}  '
            f'{before + 1:02d} {cards[before]} → {after + 1:02d} {cards[after]}'), None


def selector_probe():
    return frame(struct.pack('>BHH', 0x03, SELECTOR, 1))


class Selector:
    """Candidate input path: infer signed motion from a cyclic 16-item selector."""
    def __init__(self):
        self.last = None

    def sample(self, index):
        if not 0 <= index < SELECTOR_COUNT:
            self.last = None
            return 0
        previous, self.last = self.last, index
        if previous is None:
            return 0
        distance = (index - previous) % SELECTOR_COUNT
        if distance == SELECTOR_COUNT // 2:
            return 0  # direction cannot be inferred at exactly half a revolution
        return distance if distance < SELECTOR_COUNT // 2 else distance - SELECTOR_COUNT


class State:
    def __init__(self, clock=time.monotonic, page_probe=False, selector_input=False):
        self.clock = clock
        self.selector = Selector() if selector_input else None
        self.last_selector_reply = None
        self.page_probe = page_probe
        self.mode = self.seq = 0
        self.target = self.current = 0 if page_probe else 5
        self.last_reply = self.last_toggle = None
        self.decoder = Decoder()

    @property
    def online(self):
        return self.last_reply is not None and self.clock() - self.last_reply < 3

    def snapshot(self):
        return f'S,{self.seq},{self.mode},{self.target},{self.current},{self.target-self.current},{int(self.online)}'.encode('ascii')

    def update(self, mode, target, current):
        if (mode,target,current) == (self.mode,self.target,self.current):
            return False
        self.mode,self.target,self.current = mode,target,current
        self.seq = (self.seq + 1) % 65536
        return True

    def feed(self, data, accept_events=True):
        changed = False
        for body in self.decoder.feed(data):
            if len(body) == 9 and body.startswith(PROBE[3:8]):
                self.last_reply = self.clock()
            elif self.selector is not None and len(body) == 7 and body.startswith(selector_probe()[3:8]):
                now = self.clock()
                if self.last_selector_reply is None or now - self.last_selector_reply > .25:
                    self.selector.last = None
                self.last_selector_reply = now
                delta = self.selector.sample(int.from_bytes(body[5:], 'big'))
                if accept_events and delta:
                    value = min(50, max(0, self.target + delta))
                    changed |= self.update(self.mode, value, value)
            elif accept_events and len(body) in (5, 33) and body[0] == 0x41:
                # Mode 3 reports one register; mode 4 reports eight pairs.
                pairs = list(struct.iter_unpack('>HH', body[1:]))
                if len(pairs) == 1:
                    address, value = pairs[0]
                    if address == TARGET and value <= 50:
                        changed |= self.update(self.mode, value, value)
                    elif self.page_probe and address == 0xffff and 0x5a00 <= value <= 0x5a04:
                        level = (value - 0x5a00) * 5
                        changed |= self.update(0, level, level)
                if (TOGGLE, 1) in pairs:
                    now = self.clock()
                    if self.last_toggle is None or now-self.last_toggle >= .35:
                        self.last_toggle = now
                        changed |= self.update(1-self.mode, self.target, self.target)
        return changed

    def demo_assist(self, released):
        if self.mode != 1 or not 0 <= released <= self.target:
            raise ValueError('simulation requires assist mode and a valid release')
        return self.update(self.mode,self.target,self.target-released)

    def display(self, tile_map=()):
        words = (self.current, self.mode, self.target, *(row[self.target] for row in tile_map))
        return frame(struct.pack('>BH' + 'H'*len(words), 0x10, DISPLAY, *words))
