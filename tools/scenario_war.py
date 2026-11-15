"""User-authored legal war milestone, recorded separately from AI sealed orders."""
from pathlib import Path
import json,time,uuid
from m0_probe import write_json
from show_context import native_date_hours
from native_game import NativeGame


def ensure_war_milestone(game,spec,tags,directory,date_raw,*,poll_seconds=4):
    if not spec or date_raw<native_date_hours(spec['date']):return None
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True);path=directory/'phase.json'
    identity={'pid':game.pid,'creation_time':game.creation_time,'spec':spec,'date_raw':date_raw}
    row=json.loads(path.read_text('utf-8'))if path.exists()else None
    if row:
        if any(row.get(k)!=v for k,v in identity.items()):raise ValueError('war phase identity/date changed')
        if row.get('status')=='completed':return row
    else:
        row={**identity,'source':'user_authorized_director_preset','status':'prepared','request_prefix':'scene-war-'+uuid.uuid4().hex[:16]}
        write_json(path,row)
    # A separate explicit journal makes these preset orders distinguishable from AI choices.
    phase=NativeGame(game.pid,directory/'native_requests');prefix=row['request_prefix'];actor,target=spec['actor'],spec['target']
    states={tag:phase.country_status(tag,request_id=prefix+'.initial.'+tag)['state']for tag in tags}
    own=[tag for tag,v in states.items()if v['played_index']==v['country_index']]
    if len(own)!=1 or not all(v['paused'] and v['date_raw']==date_raw for v in states.values()):raise RuntimeError('war phase requires the exact paused owned date')
    initial=own[0];switched=False
    try:
        if initial!=actor:
            phase.control(initial,actor,request_id=prefix+'.switch');switched=True
        before=phase.war_status(actor,target,request_id=prefix+'.before');row.setdefault('before',before);write_json(path,row)
        if not before['at_war']:
            goals=phase.war_goals(actor,request_id=prefix+'.goals');matches=[g for g in goals.get('goals',[])if g.get('actor_index')==before['actor_index']and g.get('recipient_index')==before['recipient_index']and g.get('available')is True]
            if len(matches)!=1:raise RuntimeError('preset has no unique available owned war goal; no order was posted')
            handle=matches[0]['handle'];row['goal_handle']=handle
            build=phase.declare_war(actor,target,handle,request_id=prefix+'.build',construct_only=True);row['build']=build;write_json(path,row)
            if not(build.get('constructed_verified')is True and build.get('can_execute')is True and build.get('posted')is False):raise RuntimeError('normal engine rejected the preset declaration')
            postpath=phase.journal/(prefix+'.post.json')
            if postpath.exists()and 'receipt'not in json.loads(postpath.read_text('utf-8')):raise RuntimeError('war post outcome unresolved; reconcile original request, do not resend')
            post=row.get('post')
            if post is None:
                post=phase.declare_war(actor,target,handle,request_id=prefix+'.post');row['post']=post;write_json(path,row)
            if post.get('posted')is not True or post.get('queue_accepted')is not True:raise RuntimeError('preset declaration queue did not acknowledge the order')
        after=None;deadline=time.monotonic()+poll_seconds;i=0
        while time.monotonic()<deadline:
            i+=1;after=phase.war_status(actor,target,request_id=prefix+f'.after{i}');row['after']=after;write_json(path,row)
            if after.get('at_war')is True and after.get('shared_war_relation_count',0)>0:break
            time.sleep(.2)
        else:raise RuntimeError('preset declaration has a receipt but war effect is not yet confirmed; no repeat post')
        if after['date_raw']!=date_raw:raise RuntimeError('war prephase unexpectedly advanced the date')
        row.update(status='completed',posted_by_preset='post'in row,public_notice={'actor':actor,'target':target,'date_raw':date_raw,'at_war':True,'source':'user_authorized_director_preset'if 'post'in row else'already_at_war'})
        write_json(path,row)
    except Exception as e:
        row.update(status='needs_inspection',error=str(e));write_json(path,row);raise
    finally:
        if switched:phase.control(actor,initial,request_id=prefix+'.restore')
    return row
