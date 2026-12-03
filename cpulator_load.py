"""Wrap an existing raw image in address and byte directives for CPUlator's editor."""
import argparse
from pathlib import Path


def wrapper(image):
    rows = ['.text', '.org 0x10000', '.global _start', '_start:']
    for offset in range(0, len(image), 16):
        rows.append('.byte ' + ','.join(str(x) for x in image[offset:offset+16]))
    return '\n'.join(rows) + '\n'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('binary', type=Path)
    args = parser.parse_args()
    print(wrapper(args.binary.read_bytes()), end='')
