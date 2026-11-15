"""Read-only v13 efficiency caller and pure native-unit projection."""
from native_production_lifecycle import _tag, _request_id

OPERATION = "native_production_efficiency_exp_v13"

class NativeProductionEfficiency:
    def __init__(self, game): self.game=game
    def inspect(self, country, *, request_id):
        return self.game.call(OPERATION,'efficiency '+_tag(country),request_id=_request_id(request_id))

def project(raw):
    if raw.get('ok') is not True or not isinstance(raw.get('lines'),list):
        raise ValueError('native efficiency read unavailable')
    rows=[]
    for line in raw['lines']:
        row={key:line.get(key) for key in ('line_handle','native_type','military_efficiency_applicable','known')}
        if line.get('known') is True:
            for key in ('current_raw','cap_raw','cap_converted_raw'):
                if type(line.get(key)) is not int: raise ValueError('known efficiency requires native integer raws')
            if (line.get('current_percentage_points_divisor') != 32768
                    or line.get('cap_percentage_points_divisor') != 100000
                    or line.get('cap_converted_percentage_points_divisor') != 32768):
                raise ValueError('unknown native efficiency units')
            row.update(current_raw=line['current_raw'],cap_raw=line['cap_raw'],
                       current_percentage_points=line['current_raw']/32768,
                       current_fraction=line['current_raw']/3276800,
                       cap_percentage_points=line['cap_raw']/100000,
                       cap_fraction=line['cap_raw']/10000000,
                       cap_converted_raw=line['cap_converted_raw'])
        else:
            row.update(current_raw=None,cap_raw=None,current_percentage_points=None,current_fraction=None,
                       cap_percentage_points=None,cap_fraction=None,cap_converted_raw=None)
            if 'error' in line:row['error']=line['error']
        rows.append(row)
    return {'country':raw.get('country'),'date_raw':raw.get('date_raw'),'paused':raw.get('paused'),
            'complete_for_military_lines':raw.get('complete_for_military_lines') is True,'lines':rows}
