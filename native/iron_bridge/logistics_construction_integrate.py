from pathlib import Path
base=Path('tools')
def read(n):return (base/n).read_text(encoding='utf-8-sig')
def write(n,s):(base/n).write_text(s,encoding='utf-8')
def duplicate(s,needle,*,once=False):
 lines=s.splitlines(True);out=[];i=0;n=0
 while i<len(lines):
  line=lines[i]
  if needle in line and line.lstrip().startswith(('if ','elif ')):
   indent=len(line)-len(line.lstrip());j=i+1
   while j<len(lines) and (not lines[j].strip()or len(lines[j])-len(lines[j].lstrip())>indent):j+=1
   block=''.join(lines[i:j]);out.append(block)
   if not once or n==0:out.append(block.replace('recruitment','logistics'));n+=1
   i=j
  else:out.append(line);i+=1
 return ''.join(out)
files=['native_turn.py','native_proposals.py','native_observation.py','native_capture.py','native_information.py','verify_native_campaign.py','native_capabilities.py']
for name in files:
 s=read(name);marker='import native_recruitment_actions as recruitment'
 s=s.replace(marker,marker+'\nimport native_logistics_construction_actions as logistics')
 # collections share the existing dict registry, without changing original entries.
 s=s.replace('    **recruitment.FIELDS,','    **recruitment.FIELDS,\n    **logistics.FIELDS,').replace('    **recruitment.PROPOSALS,','    **recruitment.PROPOSALS,\n    **logistics.PROPOSALS,')
 if name=='native_turn.py':
  s=s.replace('templates.FLAG, recruitment.FLAG,','templates.FLAG, recruitment.FLAG, logistics.FLAG,')
  s=s.replace('    if type(plan.get(recruitment.FLAG,False)) is not bool:raise ValueError("recruitment flag must be boolean")','    if type(plan.get(recruitment.FLAG,False)) is not bool:raise ValueError("recruitment flag must be boolean")\n    if type(plan.get(logistics.FLAG,False)) is not bool:raise ValueError("logistics construction flag must be boolean")')
  s=duplicate(s,'kind in recruitment.FIELDS:')
  s=duplicate(s,"action['kind'] in recruitment.FIELDS:")
  s=s.replace('**recruitment.FIELDS}', '**recruitment.FIELDS,**logistics.FIELDS}')
  s=s.replace("or action['kind'] in recruitment.FIELDS or", "or action['kind'] in recruitment.FIELDS or action['kind'] in logistics.FIELDS or")
  s=s.replace("before=before if action['kind']==organization.KIND or action['kind'] in recruitment.FIELDS", "before=before if action['kind']==organization.KIND or action['kind'] in logistics.FIELDS or action['kind'] in recruitment.FIELDS")
  s=s.replace("(recruitment.saved_ledger(parsed,tag) if adapter is recruitment else templates.saved_ledger(parsed, tag))", "(logistics.saved_ledger(parsed,tag,port_ids=action['before']['saved']['ports']) if adapter is logistics else recruitment.saved_ledger(parsed,tag) if adapter is recruitment else templates.saved_ledger(parsed, tag))")
  s=s.replace("'equipment_conservation_verified':checked['equipment_conservation_verified'],\n                        'free_manpower_total':None,'free_manpower_status':'unknown'", "'equipment_conservation_verified':checked['equipment_conservation_verified'],\n                        'free_manpower_total':None,'free_manpower_status':'unknown'",1)
  # new domain's result has construction-specific truthful quantities.
  s=s.replace("'created_logistics':checked['created_logistics'],'verified_field':'same_hour_complete_logistics_save',\n                        'experimental':False,'equipment_conservation_verified':checked['equipment_conservation_verified'],\n                        'free_manpower_total':None,'free_manpower_status':'unknown'", "'created_logistics':checked['created_logistics'],'verified_field':'same_hour_complete_logistics_save',\n                        'experimental':False,'cost':None,'completed':False,'refund':None")
  # Date guards and return signatures use names in the existing dispatch chain.
  s=s.replace("action['kind'] in logistics.FIELDS and not logistics.ready", "action['kind'] in logistics.FIELDS and not logistics.ready")
  # Refuse a stale-guard batch; do not change state enqueue/queue2's contract.
  marker='        for action in actions:'
  if marker in s:s=s.replace(marker,"        if any(a.get('kind') in logistics.FIELDS for a in actions) and sum(a.get('kind') in logistics.FIELDS or a.get('kind','').startswith('construction.') for a in actions)>1:raise ValueError('one logistics construction/queue action per frozen country batch')\n"+marker,1)
 elif name=='native_proposals.py':
  s=duplicate(s,'kind in recruitment.FIELDS:')
  s=s.replace('else not recruitment.build_ready', 'else not logistics.build_ready(receipt,kind,args) if kind in logistics.FIELDS else not recruitment.build_ready')
 elif name=='native_observation.py':
  s=duplicate(s,'if recruitment.BLOCK in snapshots:')
  s=duplicate(s,'kind in recruitment.FIELDS:')
  s=s.replace('else not recruitment.build_ready', 'else not logistics.build_ready(receipt,candidate.get("type"),candidate.get("args",{})) if candidate.get("type") in logistics.FIELDS else not recruitment.build_ready')
 elif name=='native_capture.py':
  s=s.replace('native_recruitment=False,','native_recruitment=False, native_logistics_construction=False,')
  s=s.replace('    if native_recruitment and matching_save_path is None:raise ValueError("recruitment requires matching full save")','    if native_recruitment and matching_save_path is None:raise ValueError("recruitment requires matching full save")\n    if type(native_logistics_construction)is not bool:raise ValueError("logistics construction flag must be boolean")\n    if native_logistics_construction and matching_save_path is None:raise ValueError("logistics construction requires matching complete save")')
  marker='    recruitment_capabilities=call("call",recruitment.OPERATION,"status") if native_recruitment else None'
  s=s.replace(marker,'    logistics_capabilities=call("call",logistics.OPERATION,"status") if native_logistics_construction else None\n    if logistics_capabilities is not None and not logistics.ready(logistics_capabilities):raise RuntimeError("formal logistics backend unavailable")\n'+marker)
  s=duplicate(s,'if recruitment_capabilities is not None:')
  s=duplicate(s,'if recruitment.BLOCK in snapshot:')
  s=s.replace('block.update(saved=logistics.saved_ledger(parsed,tag),saved_date_raw=date_raw)','block.update(saved=logistics.saved_ledger(parsed,tag,world=native_world),saved_date_raw=date_raw)')
  s=s.replace('or native_recruitment or native_division_templates','or native_recruitment or native_logistics_construction or native_division_templates')
 elif name=='native_information.py':
  s=s.replace('if recruitment.BLOCK in observed:result.update(recruitment.collections(observed[recruitment.BLOCK],tag,observed["date_raw"]))','if recruitment.BLOCK in observed:result.update(recruitment.collections(observed[recruitment.BLOCK],tag,observed["date_raw"]))\n    if logistics.BLOCK in observed:result.update(logistics.collections(observed[logistics.BLOCK],tag,observed["date_raw"]))')
 elif name=='native_capabilities.py':
  # import is inside capability_report: keep indentation on added import.
  s=s.replace('\nimport native_logistics_construction_actions as logistics','\n    import native_logistics_construction_actions as logistics')
  s=duplicate(s,'if recruitment.BLOCK in observed:')
 elif name=='verify_native_campaign.py':
  s=duplicate(s,"if action['kind'] in recruitment.FIELDS:")
  s=duplicate(s,'if recruitment.BLOCK in snap:')
  s=s.replace('else recruitment.receipt_ready','else logistics.receipt_ready(ack,action["kind"],action,posted=True,quote=action["quote"]) if action["kind"] in logistics.FIELDS else recruitment.receipt_ready')
 write(name,s)
# Flag propagation uses existing established capture/plan show routes.
for name in ['native_campaign.py','model_trial.py']:
 s=read(name).replace("'native_recruitment','native_division_templates'","'native_recruitment','native_logistics_construction','native_division_templates'")
 if name=='model_trial.py':
  marker="                if show_config.get('native_recruitment')is True:"
  a=s.index(marker);e=s.index('\n',a)
  s=s[:e]+"\n                if show_config.get('native_logistics_construction')is True:payload['task']+=' 可查native_logistics_ports、native_logistics_queue、native_logistics_railways。提议logistics.port.upgrade {province_id,building_type_id}或logistics.port.cancel {line_handle}，logistics.railway.upgrade {province_a,province_b}仅真实既有本国铁路边+1，logistics.railway.cancel {line_handle}只取消真实单级队列。日期、完整队列守卫与等级由软件绑定；铁路mode0正常插队，费用/进度未知不编造，排队不等于建成。'"+s[e:]
 write(name,s)
