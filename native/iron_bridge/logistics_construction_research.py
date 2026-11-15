import sys,struct
sys.path.insert(0,'tools')
from native_pe_inspect import PeInspector,recorded_function
p=PeInspector('F:/SteamLibrary/steamapps/common/Hearts of Iron IV/hoi4.exe')
for sec in p.pe.sections:
 d=sec.get_data();start=0
 while True:
  i=d.find(b'.?AV',start)
  if i<0:break
  end=d.find(b'\0',i);name=d[i:end];start=i+4
  if name not in (b'.?AVCRailwayManager@@',b'.?AVCProvinceRailwayInfo@@'):continue
  td=sec.VirtualAddress+i-16;needle=struct.pack('<I',td)
  print(name.decode(),hex(td))
  for s2 in p.pe.sections:
   dd=s2.get_data();j=0
   while True:
    j=dd.find(needle,j)
    if j<0:break
    col=s2.VirtualAddress+j-12;j+=4
    if p.pe.get_data(col,4)!=b'\x01\0\0\0':continue
    ptr=struct.pack('<Q',p.base+col)
    for s3 in p.pe.sections:
     z=s3.get_data().find(ptr)
     if z>=0:
      vt=s3.VirtualAddress+z+8
      print(' vtable',hex(vt),'functions',[hex(struct.unpack('<Q',p.pe.get_data(vt+k*8,8))[0]-p.base) for k in range(8)])
      p.references(vt)


