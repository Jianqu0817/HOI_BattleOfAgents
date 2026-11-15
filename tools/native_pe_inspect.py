"""Offline PE disassembly and RIP-relative references; no game process access.

Unwind records do not cover every leaf function. An address outside a recorded
function is dumped from that address, never silently moved to the previous one.
Requires the development-only pefile and capstone packages.
"""
from __future__ import annotations

import argparse
import bisect
import json
from pathlib import Path
import re
import struct


def source_pin_records(source):
    """Extract literal RVA/byte calls, not dynamically computed pins."""
    pattern = r'\bpin\(\s*(?:image\s*,\s*)?(0x[0-9a-fA-F]+)\s*,\s*"([0-9a-fA-F]+)"\s*\)'
    records = []
    for match in re.finditer(pattern, source):
        records.append({'line': source.count('\n', 0, match.start()) + 1,
                        'rva': int(match[1], 16), 'expected': bytes.fromhex(match[2])})
    return records


def lea_references(data, data_rva, target_rva):
    position = 0
    while True:
        opcode = data.find(b'\x8d', position)
        if opcode < 0: return
        position = opcode + 1
        start = opcode - 1
        # REX.R=1 selects r8..r15 (4c 8d...), common in real constructors.
        if (start >= 0 and data[start] & 0xf8 == 0x48 and start + 7 <= len(data)
                and data[start + 2] & 0xc7 == 0x05):
            displacement = struct.unpack_from('<i', data, start + 3)[0]
            rva = data_rva + start
            if rva + 7 + displacement == target_rva:
                yield rva


def recorded_function(functions, rva):
    i = bisect.bisect_right(functions, (rva, 0xffffffffffffffff)) - 1
    if i >= 0 and functions[i][0] <= rva < functions[i][1]:
        return functions[i]
    return None


class PeInspector:
    def __init__(self, path, *, disassemble=True):
        import pefile
        self.pe = pefile.PE(str(path), fast_load=True)
        self.base = self.pe.OPTIONAL_HEADER.ImageBase
        self.functions, self.decoder = [], None
        if disassemble:
            import capstone
            self.pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_EXCEPTION']])
            self.functions = sorted((row.struct.BeginAddress, row.struct.EndAddress)
                                    for row in getattr(self.pe, 'DIRECTORY_ENTRY_EXCEPTION', []))
            self.decoder = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)

    def dump(self, rva, span=None):
        function = recorded_function(self.functions, rva)
        if span is not None:
            if not 1 <= span <= 65536: raise ValueError('span must be 1..65536 bytes')
            begin, end = rva, rva + span
        elif function:
            begin, end = function
        else:
            begin, end = rva, rva + 96
        print(f'RVA {rva:#x}; unwind={function}; dump={begin:#x}..{end:#x}')
        for instruction in self.decoder.disasm(self.pe.get_data(begin, end - begin), begin):
            print(f'{instruction.address:08x}: {instruction.mnemonic} {instruction.op_str}')

    def references(self, target):
        for section in self.pe.sections:
            if section.Characteristics & 0x20000000:
                for rva in lea_references(section.get_data(), section.VirtualAddress, target):
                    print(f'{rva:#x} unwind={recorded_function(self.functions, rva)}')

    def verify_pins(self, source):
        records = source_pin_records(Path(source).read_text(encoding='utf-8-sig'))
        if not records: raise ValueError('No literal RVA/byte pins found in this source')
        rows = []
        for record in records:
            expected = record['expected']
            actual = self.pe.get_data(record['rva'], len(expected))
            rows.append({'line': record['line'], 'rva': hex(record['rva']), 'expected': expected.hex(),
                         'actual': actual.hex(), 'matched': actual == expected})
        print(json.dumps({'source': str(source), 'literal_pins_only': True, 'pins': rows}, indent=2))
        return all(row['matched'] for row in rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--exe', type=Path, required=True)
    sub = parser.add_subparsers(dest='command', required=True)
    dump = sub.add_parser('dump'); dump.add_argument('rva', type=lambda s: int(s, 0)); dump.add_argument('--span', type=lambda s: int(s, 0))
    refs = sub.add_parser('refs'); refs.add_argument('target_rva', type=lambda s: int(s, 0))
    pins = sub.add_parser('pins'); pins.add_argument('source', type=Path)
    args = parser.parse_args()
    inspector = PeInspector(args.exe, disassemble=args.command != 'pins')
    if args.command == 'dump': inspector.dump(args.rva, args.span)
    elif args.command == 'refs': inspector.references(args.target_rva)
    elif not inspector.verify_pins(args.source): raise SystemExit(1)


if __name__ == '__main__': main()
