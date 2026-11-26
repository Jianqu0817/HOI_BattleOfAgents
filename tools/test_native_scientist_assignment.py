from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

import native_scientist_assignment as action


ACTOR = "ITA"
DATE_RAW = 60793803
PROGRAM = "0x900000053"
OLD = "0x9c800000049"
NEW = "0x9ca00000049"


def native(lead=None):
    return {
        "ok": True, "operation": action.OPERATION, "scope": action.SCOPE,
        "country": ACTOR, "date_raw": DATE_RAW, "paused": True, "played": True,
        "programs": [{
            "program_handle": PROGRAM, "scientist_handle": lead,
            "province_id": 11751, "template_id": 30978, "controlled": True,
            "level": 1, "healthy_levels": 1, "partial_health_raw": 0,
            "active_project": False, "dismantling": False, "removal_pending": False, "supporting_count": 0,
            "lead_removable": lead is not None, "eligible_scientists": [] if lead else [NEW],
        }],
    }


def stock(lead=None, *, player="GER"):
    facility = {
        "country": ACTOR, "id": {"type":83, "id":9}, "building": "air_facility",
        "supply": {"tag": ACTOR, "province_id":11751},
    }
    if lead is not None:
        facility["scientist"] = {"scientist": {"type":73, "id":int(lead,16)>>32}}
    return {
        "date": "1939.12.7.4", "player": player,
        "provinces": {"11751": {"buildings": {"air_facility": {"level":1, "healthy_levels":1, "partial_health":0}}}},
        "countries": {ACTOR: {
            "politics": {"political_power": 52.75},
            "characters": {"character_status": [
                {"scientist": True, "character": {"type":73, "id":key}} for key in (2504,2506)
            ]},
            "program_status": {"program":facility, "breakthrough":{"specialization_air":28434}, "project_pool":{}},
        }},
    }


def captured(directory, lead=None):
    status = dict.fromkeys(("ok", "ready", "abi_ready", "live_validated", "normal_command_queue",
                            *action.FEATURES.values()), True)
    status.update(operation=action.OPERATION, experimental=False)
    ref = action.write_evidence(stock(lead), ACTOR, DATE_RAW, Path(directory)/"science.json")
    return {"capabilities":status, "state":native(lead), "private_evidence":ref}


class ScientistAssignmentTests(TestCase):
    def test_saved_role_does_not_make_a_stock_candidate(self):
        with TemporaryDirectory() as directory:
            block = captured(directory)
            with self.assertRaisesRegex(ValueError, "current stock roster"):
                action.bind(action.ASSIGN, {"program_handle":PROGRAM,"scientist_handle":OLD},block,ACTOR,DATE_RAW)
            args = action.bind(action.ASSIGN, {"program_handle":PROGRAM,"scientist_handle":NEW},block,ACTOR,DATE_RAW)
            self.assertEqual(action.payload(ACTOR,action.ASSIGN,args,build=True),
                             (action.OPERATION, f"buildAssign ITA {DATE_RAW} {PROGRAM} 11751 {NEW}"))

    def test_native_link_does_not_replace_ordinary_save_or_research_stability(self):
        with TemporaryDirectory() as directory:
            args = action.bind(action.ASSIGN, {"program_handle":PROGRAM,"scientist_handle":NEW},
                               captured(directory),ACTOR,DATE_RAW)
            baseline = stock(NEW, player=ACTOR)
            observed = native(NEW)
            self.assertTrue(action.saved_checks(action.ASSIGN,args,baseline,observed=observed)["verified"])
            wrong_research = deepcopy(baseline)
            wrong_research["countries"][ACTOR]["program_status"]["breakthrough"]["specialization_air"] += 1
            self.assertFalse(action.saved_checks(action.ASSIGN,args,wrong_research,observed=observed)["verified"])
            wrong_power = deepcopy(baseline)
            wrong_power["countries"][ACTOR]["politics"]["political_power"] -= 1
            self.assertFalse(action.saved_checks(action.ASSIGN,args,wrong_power,observed=observed)["verified"])
            wrong_actor = {**baseline, "player":"GER"}
            self.assertFalse(action.saved_checks(action.ASSIGN,args,wrong_actor,observed=observed)["verified"])

    def test_remove_is_exact_and_retention_does_not_count_paused_same_hour(self):
        with TemporaryDirectory() as directory:
            block = captured(directory, OLD)
            target = {"program_handle":PROGRAM,"scientist_handle":OLD}
            with self.assertRaises(ValueError):
                action.bind(action.REMOVE,{**target,"scientist_handle":NEW},block,ACTOR,DATE_RAW)
            args = action.bind(action.REMOVE,target,block,ACTOR,DATE_RAW)
            empty = native()
            witness = action.retention_target(action.REMOVE,args,empty)
            self.assertIsNone(witness["scientist_handle"])
            self.assertFalse(action.effect(action.REMOVE,args,empty,after_clock=True,verified_target=witness))
            self.assertTrue(action.effect(action.REMOVE,args,{**empty,"date_raw":DATE_RAW+1},
                                          after_clock=True,verified_target=witness))
