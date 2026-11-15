import struct
import unittest

from native_pe_inspect import lea_references, recorded_function, source_pin_records


class PeInspectionTests(unittest.TestCase):
    def test_literal_pins_are_parsed_with_source_lines(self):
        result = source_pin_records('x\nsidecar::pin(image, 0xAB, "4053") || pin(0x10, "48")\npin(address, bytes)')
        self.assertEqual(result, [{'line': 2, 'rva': 0xab, 'expected': b'\x40\x53'},
                                  {'line': 2, 'rva': 0x10, 'expected': b'\x48'}])
    def test_leaf_does_not_inherit_previous_unwind_function(self):
        functions = [(0x100, 0x120), (0x200, 0x220)]
        self.assertEqual(recorded_function(functions, 0x110), (0x100, 0x120))
        self.assertIsNone(recorded_function(functions, 0x120))
        self.assertIsNone(recorded_function(functions, 0x150))
        self.assertIsNone(recorded_function(functions, 0x80))

    def test_whole_text_scan_finds_a_leaf_reference(self):
        data = b'\xcc' * 8 + b'\x48\x8d\x05' + struct.pack('<i', 0x400 - (0x108 + 7)) + b'\xc3'
        self.assertEqual(list(lea_references(data, 0x100, 0x400)), [0x108])
        self.assertEqual(list(lea_references(data, 0x100, 0x401)), [])
        high_register = b'\x4c\x8d\x05' + struct.pack('<i', 0x400 - (0x100 + 7))
        self.assertEqual(list(lea_references(high_register, 0x100, 0x400)), [0x100])
        self.assertEqual(list(lea_references(b'\x8d' + high_register[:4], 0x100, 0x400)), [])


if __name__ == '__main__': unittest.main()
