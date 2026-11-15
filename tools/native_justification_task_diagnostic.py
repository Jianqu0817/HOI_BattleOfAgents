"""Root-only bounded VM_READ of one already-created 0x90-byte task; no RPC or writes."""
import argparse
import json
from pathlib import Path
import struct


def decode(data, image_base, actor_index, recipient_index):
    if len(data)!=0x90:raise ValueError("exact 0x90-byte task snapshot required")
    q=lambda at:struct.unpack_from("<Q",data,at)[0]
    i=lambda at:struct.unpack_from("<i",data,at)[0]
    signed=lambda at:struct.unpack_from("<q",data,at)[0]
    if q(0)!=image_base+0x29c1d40 or i(8)!=0x3407 or i(0x10)!=actor_index or i(0x14)!=recipient_index:
        raise ValueError("task vtable/type/actor/recipient mismatch; no further reads")
    return dict(size=0x90,raw_hex=data.hex(),vtable_rva="0x29c1d40",type=i(8),actor_index=i(0x10),recipient_index=i(0x14),
                raw_i64_fields={hex(at):signed(at)for at in(0x18,0x20,0x28)},
                raw_date_wrappers={hex(at):dict(first_vtable=hex(q(at)),storage_i32=i(at+8),second_vtable=hex(q(at+16)),
                    equals_constructor_sentinel=i(at+8)==919791264)for at in(0x30,0x48)},
                byte_60=data[0x60],state_vector_header=dict(data=hex(q(0x68)),capacity=i(0x70),count=i(0x74),allocator=hex(q(0x78))),
                cb_type_pointer=hex(q(0x80)),threat_storage_u64=hex(q(0x88)),
                qwords={hex(at):hex(q(at))for at in range(0,0x90,8)},
                date_interpretation="raw storage only; ctor sentinel is not a timestamp; no live getter called")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pid",type=int,required=True);p.add_argument("--creation-time",type=int,required=True)
    p.add_argument("--image-base",type=lambda s:int(s,0),required=True);p.add_argument("--task-handle",type=lambda s:int(s,0),required=True)
    p.add_argument("--actor-index",type=int,required=True);p.add_argument("--recipient-index",type=int,required=True)
    p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    if a.output.exists():raise ValueError("diagnostic output exists; preserve original evidence")
    from native_rpc import process_creation_time
    from native_capture import ReadProcess
    if process_creation_time(a.pid)!=a.creation_time:raise RuntimeError("process lifetime mismatch")
    # Exactly one target object read; no pointer chasing, global scans, injections,
    # engine calls, Post, clock, save, or process write access.
    with ReadProcess(a.pid)as reader:data=reader.read(a.task_handle,0x90)
    result=decode(data,a.image_base,a.actor_index,a.recipient_index)
    if process_creation_time(a.pid)!=a.creation_time:raise RuntimeError("process lifetime changed during read")
    result.update(pid=a.pid,creation_time=a.creation_time,task_handle=hex(a.task_handle),read_ranges=[dict(address=hex(a.task_handle),size=0x90)])
    a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps({k:result[k]for k in("task_handle","size","actor_index","recipient_index","raw_i64_fields","raw_date_wrappers")},ensure_ascii=False))

if __name__=="__main__":main()
