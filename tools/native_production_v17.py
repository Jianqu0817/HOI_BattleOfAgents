"""Formal, journaled production scope validated by v12--v15 live samples.

No implicit clock, game process access, MIO choice, or refit writes.
"""
from native_production_lifecycle import _tag, _date, _count, _handle, _nonnegative, _request_id
OPERATION='native_production_v17'

def line_handle(value):
    try:return _handle(value,56,'line')
    except ValueError:return _handle(value,57,'line')

class NativeProductionV17:
    def __init__(self,game):self.game=game
    def _call(self,payload,request_id):return self.game.call(OPERATION,payload,request_id=_request_id(request_id))
    def status(self,*,request_id):return self._call('status',request_id)
    def inspect(self,country,*,request_id):return self._call('list '+_tag(country),request_id)
    def models(self,country,*,request_id):return self._call('models '+_tag(country),request_id)
    def mios(self,country,variant,*,request_id):return self._call(f"mios {_tag(country)} {_handle(variant,70,'variant')}",request_id)
    def efficiency(self,country,*,request_id):return self._call('efficiency '+_tag(country),request_id)
    def add_line(self,country,date_raw,queue_count,variant,*,manufacturer_selection,request_id,post=False):
        if type(post)is not bool:raise ValueError('post must be boolean')
        if manufacturer_selection!='none':raise ValueError('formal Add requires explicit no-MIO choice')
        stage='post' if post else 'build'
        return self._call(f"line_add_{stage} {_tag(country)} {_date(date_raw)} {_count(queue_count)} {_handle(variant,70,'variant')} none",request_id)
    def set_model(self,country,date_raw,line,priority,requested,old_variant,target_variant,*,request_id,post=False):
        if type(post)is not bool:raise ValueError('post must be boolean')
        old,target=_handle(old_variant,70,'old_variant'),_handle(target_variant,70,'target_variant')
        if old==target:raise ValueError('model unchanged')
        stage='post' if post else 'build'
        return self._call(f"line_model_{stage} {_tag(country)} {_date(date_raw)} {line_handle(line)} {_nonnegative(priority,'priority')} {_nonnegative(requested,'requested')} {old} {target}",request_id)
    def remove_line(self,country,date_raw,line,priority,requested,variant,*,request_id,post=False):
        if type(post)is not bool:raise ValueError('post must be boolean')
        stage='post' if post else 'build'
        return self._call(f"line_remove_{stage} {_tag(country)} {_date(date_raw)} {line_handle(line)} {_nonnegative(priority,'priority')} {_nonnegative(requested,'requested')} {_handle(variant,70,'variant')}",request_id)
