"""Registry for separately opted-in template5 unused and template10 normal edits."""
import native_division_template_edit5_actions as legacy
import native_division_template_in_use_actions as in_use

MODULE=legacy.MODULE
FLAG=legacy.FLAG
BLOCK=legacy.BLOCK
OPERATION=legacy.OPERATION
SCHEMA=legacy.SCHEMA
REMOVE=legacy.REMOVE
DOMAINS=(legacy,in_use)
FLAGS=tuple(d.FLAG for d in DOMAINS)
FIELDS={**legacy.FIELDS,**in_use.FIELDS}
PROPOSALS={**legacy.PROPOSALS,**in_use.PROPOSALS}
_legacy=legacy._legacy
_legacy_quote=legacy._legacy_quote
_unfrozen_saved=legacy._unfrozen_saved
collect=legacy.collect


def adapter(kind):return in_use if kind in in_use.FIELDS else legacy

def _for_raw(raw):return in_use if isinstance(raw,dict) and raw.get('operation')==in_use.OPERATION else legacy

def domain(kind):return adapter(kind).domain(kind)
def ready(status):return _for_raw(status).ready(status)
def enabled(block):return _for_raw(block.get('capabilities') if isinstance(block,dict) else None).enabled(block)
def _native(raw,tag,date):return _for_raw(raw)._native(raw,tag,date)
def state(block,tag,date_raw=None):return _for_raw(block.get('state')).state(block,tag,date_raw)
def quote_payload(tag,kind,target,block,date):return adapter(kind).quote_payload(tag,kind,target,block,date)
def prepare_quote(kind,target,block,tag,date,call):return in_use.prepare_quote(kind,target,block,tag,date,call) if kind in in_use.FIELDS else block

def receipt_ready(receipt,kind,**kwargs):return adapter(kind).receipt_ready(receipt,kind,**kwargs)
def bind(kind,target,block,tag,date,quote):return adapter(kind).bind(kind,target,block,tag,date,quote)
def payload(tag,kind,args,*,build=False):return adapter(kind).payload(tag,kind,args,build=build)
def baseline(kind,args,current):return adapter(kind).baseline(kind,args,current)
def resources(kind,args):return adapter(kind).resources(kind,args)
def impact(kind,args,before,current,*,after_clock=False):return adapter(kind).impact(kind,args,before,current,after_clock=after_clock)
def effect(kind,args,current,**kwargs):return adapter(kind).effect(kind,args,current,**kwargs)
def collections(block,tag,date):return _for_raw(block.get('state')).collections(block,tag,date)
def build_ready(receipt,kind,args):return adapter(kind).build_ready(receipt,kind,args)
