"""Two real orchestration turns with fake completions: no model/game calls."""
import json,tempfile,unittest
from pathlib import Path
from itertools import count
from unittest.mock import patch
from test_native_proposals import proposal_observation
from test_showrunner import CONFIG,intent
from showrunner import settings
from model_trial import decide
from native_observation import _digest

class GavelFlowTests(unittest.TestCase):
    def test_two_turn_offers_archive_without_losing_host_or_secret_channel(self):
        tags=['AUS','ITA'];serial=count(1)
        show=settings({'native_projection_version':'iron.native-brief.v6','active_player_tools':True,
            'strict_public_context':True,'micro_diplomacy':True,'communication_rounds':3,
            'deal_gavel':True,'backstage_gm':True,'table_host':True,'referee_model':CONFIG,
            'profiles':{t:{}for t in tags}},tags)
        def answer(config,messages):
            p=json.loads(messages[1]['content'])
            if 'countries'in p and 'rules'in p:
                value={'reviews':[{'country':x['country'],'request_sha256':x['request_sha256'],'approved':True,'reason':'legal'}for x in p['countries']]}
            elif p.get('visibility')=='public':
                ledger=next(x for x in reversed(p['public_board'])if x['kind']=='public_deal_ledger')
                value={'commentary':[{'ref':ledger['id'],'text':'按公开台账收束。'}]}
            else:
                own=p['own_observation'];tag=own['identity']['country'];other=next(t for t in tags if t!=tag);phase=own.get('phase','diplomacy');turn=own['identity']['turn_id']
                if phase=='intent':value=intent(tag)
                elif phase=='private':value={'country':tag,'to':other,'message':'私下商量SECRET，公开不透露。'}
                elif phase=='reply':value={'country':tag,'replies':[{'to':other,'message':'秘密回复SECRET。'}]}
                elif phase=='decision':value={'identity':own['identity'],'actions':[],'reason':'维持。'}
                else:
                    r=len(p['public_diplomacy'])//2+1
                    if r==3:self.assertEqual(len(p['public_host_messages']),1)
                    self.assertNotIn('SECRET',json.dumps(p))
                    if turn==1 and r==1:
                        text='我报价一个联队，七十二小时，换一个联队。'
                        value={'country':tag,'message':text,'deals':[{'action':'offer','offer_id':tag+'-1-a','quote':text,'target':other,'terms':{'direction':'掩护','quantity':1,'unit':'联队','time_window':'72小时','exchange':'一个联队','capability':'air_support'}}]}
                    elif r==1 or turn==1:
                        text='拒绝这笔交易。';value={'country':tag,'message':text,'deals':[{'action':'refuse','offer_id':other+'-1-a','quote':text}]}
                    else:value={'country':tag,'message':'旧交易流拍，换个话题。','deals':[]}
            return value,{'response_id':'test-'+str(next(serial)),'requested_model':config['model'],'returned_model':config['model'],'usage':{'total_tokens':10}}
        with tempfile.TemporaryDirectory()as d,patch('model_trial.complete',side_effect=answer):
            history=[]
            for turn in [1,2]:
                root=Path(d)/str(turn)
                for tag in tags:
                    own=proposal_observation(tag)[0];own['turn_id']=turn;own.pop('observation_id');own['observation_id']=_digest(own);p=root/'observations'/f'{tag}.json';p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(own),'utf-8')
                cfg={**show,'deal_history':history}
                out=decide(root,CONFIG,tags,communication_rounds=3,private_diplomacy=True,show_config=cfg)
                self.assertEqual(json.loads((root/'decision_result.json').read_text('utf-8'))['status'],'approved')
                pub=json.loads((root/'public_diplomacy.json').read_text('utf-8'));self.assertTrue(all('deals'in p for p in pub));self.assertNotIn('SECRET',json.dumps(pub));history.append({'turn_id':turn,'public_diplomacy':pub})
                ledger=json.loads((root/'public_deals.json').read_text('utf-8'))
                if turn==2:self.assertEqual(len(ledger['archived']),2)

if __name__=='__main__':unittest.main()
