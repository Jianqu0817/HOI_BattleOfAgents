import json
from pathlib import Path
import tempfile
import unittest

from model_trial import recover_observation_baseline


class BaselineSaveHourTests(unittest.TestCase):
    def seed(self, root, metadata_date, parsed_date):
        capture=root/'capture';capture.mkdir(parents=True)
        state={'date':parsed_date,'countries':{'GER':{},'ITA':{}}}
        (capture/('iron_'+root.name+'_before.json')).write_text(json.dumps(state),encoding='utf-8')
        (capture/'baseline.json').write_text(json.dumps({'path':str(root/'exact.hoi4'),'parsed_date':metadata_date}),encoding='utf-8')

    def test_saved_hour24_and_padded_dates_recover_without_loading_game(self):
        with tempfile.TemporaryDirectory()as folder:
            root=Path(folder)/'trial';self.seed(root,'1936.02.28.24','1936.2.28.24')
            save,parsed,state=recover_observation_baseline(root,['GER','ITA'],root/'userdir')
            self.assertEqual(save['parsed_date'],'1936.2.28.24')
            self.assertEqual(state['date'],'1936.2.28.24')

    def test_one_hour_disagreement_stays_rejected(self):
        with tempfile.TemporaryDirectory()as folder:
            root=Path(folder)/'trial';self.seed(root,'1936.2.28.23','1936.2.28.24')
            with self.assertRaisesRegex(ValueError,'metadata and parsed date disagree'):
                recover_observation_baseline(root,['GER','ITA'],root/'userdir')
