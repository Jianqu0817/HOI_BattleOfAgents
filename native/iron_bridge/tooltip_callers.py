import sys,struct
sys.path.insert(0,'tools')
from native_pe_inspect import PeInspector,recorded_function
p=PeInspector('F:/SteamLibrary/steamapps/common/Hearts of Iron IV/hoi4.exe')
for s in p.pe.sections:
 if not s.Characteristics&0x20000000:continue
 d=s.get_data();i=-1
 while True:
  i=d.find(b'\xe8',i+1)
  if i<0 or i+5>len(d):break
  r=s.VirtualAddress+i
  if r+5+struct.unpack_from('<i',d,i+1)[0]==0x2bb5a0:
   print(hex(r),recorded_function(p.functions,r));p.dump(r-40,100)
