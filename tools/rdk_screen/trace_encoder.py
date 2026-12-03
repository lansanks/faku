"""Read-only LT268B encoder bench trace; run with the bridge stopped."""
import argparse
import fcntl
import struct
import termios
import time

import serial
from bridge_state import Decoder, SELECTOR, selector_probe


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seconds', type=int, choices=range(5, 121), default=30, metavar='5–120')
    args = parser.parse_args()
    decoder = Decoder()
    start = time.monotonic()
    deadline = start + args.seconds
    previous = None
    replies = 0
    with serial.Serial('/dev/ttyS1', 57600, timeout=.04, write_timeout=.2, exclusive=True) as port:
        fcntl.ioctl(port.fileno(), termios.TIOCEXCL)
        while time.monotonic() < deadline:
            port.write(selector_probe())
            for data in decoder.feed(port.read(512)):
                elapsed = time.monotonic() - start
                if len(data) == 7 and data[:5] == struct.pack('>BHH', 3, SELECTOR, 1):
                    reply = int.from_bytes(data[5:], 'big')
                    replies += 1
                    if reply != previous:
                        print(f'{elapsed:7.3f} selector {previous} -> {reply}', flush=True)
                        previous = reply
                elif len(data) in (5,33) and data[0] == 0x41:
                    pairs = ' '.join(f'{a:04X}={v:04X}' for a,v in struct.iter_unpack('>HH',data[1:]))
                    print(f'{elapsed:7.3f} feedback {pairs}', flush=True)
    print(f'Valid selector replies: {replies}')
    return int(replies == 0)


if __name__ == '__main__':
    raise SystemExit(main())
