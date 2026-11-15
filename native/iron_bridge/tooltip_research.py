"""Offline tooltip-method evidence for the pinned HOI4 image; never opens a process."""
import argparse
from pathlib import Path
import struct
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from native_pe_inspect import PeInspector, recorded_function

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--exe", type=Path, default=Path("F:/SteamLibrary/steamapps/common/Hearts of Iron IV/hoi4.exe"))
args = parser.parse_args()
p = PeInspector(args.exe)
print("file_size", hex(args.exe.stat().st_size), "timestamp", hex(p.pe.FILE_HEADER.TimeDateStamp),
      "image_size", hex(p.pe.OPTIONAL_HEADER.SizeOfImage))
for rva in (0x27a7e00, 0x27a7e10, 0x27ad368, 0x27ad378):
    print(hex(rva), p.pe.get_data(rva, 80).split(b"\0", 1)[0].decode("ascii"))
for rva, span in ((0xaa1c, 0x80), (0x2666b0, None), (0x210ed0, 8), (0x211760, 8), (0x2bb5a0, 0x80)):
    p.dump(rva, span)
# All direct calls to the GUI-state getter that immediately read tooltip-enabled +0x10.
for section in p.pe.sections:
    if not section.Characteristics & 0x20000000:
        continue
    data = section.get_data()
    at = -1
    while True:
        at = data.find(b"\xe8", at + 1)
        if at < 0 or at + 5 > len(data):
            break
        rva = section.VirtualAddress + at
        if rva + 5 + struct.unpack_from("<i", data, at + 1)[0] != 0x211760:
            continue
        instructions = list(p.decoder.disasm(data[at + 5:at + 75], rva + 5))
        if any("[rax + 0x10]" in ins.op_str for ins in instructions):
            print("tooltip flag consumer", hex(rva), "unwind", recorded_function(p.functions, rva))
            for ins in instructions[:8]:
                print(hex(ins.address), ins.mnemonic, ins.op_str)
