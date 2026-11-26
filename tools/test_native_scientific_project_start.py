from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

import native_scientific_project_start as start


ACTOR, DATE, RAW = "ITA", "1939.12.7.7", 60793806
PROGRAM, PROJECT, LEAD = "0x900000053", "0xec00000056", "0x9c800000049"
KEY = "sp_air_radar"
BALANCES = dict.fromkeys(start.SPECIALIZATIONS, 3780) | {"specialization_air":28434}
CHOICE = {
    "project_handle":PROJECT, "project_key":KEY, "started":False, "completed":False, "attached_program_handle":None,
    "can_start":True, "breakthrough_cost_points":{"specialization_air":1},
}


def native(*, active=False, date=RAW):
    selected = {key:CHOICE[key] for key in start.PROJECT_FIELDS}
    selected.update(started=True, attached_program_handle=PROGRAM)
    return {
        "ok":True, "operation":start.OPERATION, "scope":start.SCOPE, "country":ACTOR,
        "date_raw":date, "paused":True, "played":True,
        "breakthrough_balances_raw":BALANCES | ({"specialization_air":18434} if active else {}),
        "programs":[{
            "program_handle":PROGRAM, "scientist_handle":LEAD, "province_id":11751, "controlled":True,
            "level":1, "healthy_levels":1, "partial_health_raw":0, "active_project":selected if active else None,
            "candidates":[] if active else [deepcopy(CHOICE)],
        }],
    }


def stock(*, active=False, date=DATE, actor=ACTOR):
    facility = {
        "country":ACTOR, "id":{"type":83, "id":9}, "building":"air_facility",
        "supply":{"tag":ACTOR, "province_id":11751}, "scientist":{"scientist":{"type":73, "id":2504}},
    }
    project = {
        "id":{"type":86, "id":236}, "start":active, "completed":False,
        "progress":{"current_state":0, "prototype_state":{"project_progress":0, "iterations":0, "phase_progress":0}},
    }
    if active:
        facility["project"] = KEY
        project["program"] = facility["id"]
    pool = {
        KEY:project,
        "sp_air_jet_engine":{"id":{"type":86, "id":226}, "start":False, "completed":False},
    }
    return {
        "date":date, "player":actor,
        "provinces":{"11751":{"buildings":{"air_facility":{"level":1, "healthy_levels":1, "partial_health":0}}}},
        "countries":{ACTOR:{
            "politics":{"political_power":340.45348},
            "characters":{"character_status":{"scientist":True, "character":{"type":73, "id":2504}}},
            "program_status":{"program":facility, "breakthrough":native(active=active)["breakthrough_balances_raw"],
                              "project_pool":{"project":pool}},
        }},
    }


def capture(directory):
    capabilities = dict.fromkeys(("ok", "ready", "normal_command_queue", "stock_project_chooser"), True)
    capabilities["operation"] = start.OPERATION
    path = Path(directory)/"science.json"
    return {"capabilities":capabilities, "state":native(), "private_evidence":start.write_evidence(stock(), ACTOR, RAW, path)}


class ScientificProjectStartTests(TestCase):
    def test_visible_stock_id_and_funded_cost_are_both_required(self):
        with TemporaryDirectory() as directory:
            block = capture(directory)
            target = {"project_handle":PROJECT, "program_handle":PROGRAM}
            args = start.bind(start.START, target, block, ACTOR, RAW)
            self.assertEqual(start.payload(ACTOR, start.START, args, build=True),
                             (start.OPERATION, f"buildStart ITA {RAW} {PROGRAM} 11751 {PROJECT}"))
            offer = block["state"]["programs"][0]["candidates"][0]
            offer["breakthrough_cost_points"]["specialization_air"] = 3
            with self.assertRaisesRegex(ValueError, "unaffordable"):
                start.bind(start.START, target, block, ACTOR, RAW)
            offer["can_start"] = False
            self.assertIsNone(start.collections(block, ACTOR, RAW)[0]["available_action"])
            with self.assertRaisesRegex(ValueError, "exact eligible project"):
                start.bind(start.START, target, block, ACTOR, RAW)

    def test_matching_normal_save_independently_checks_charge_and_other_projects(self):
        with TemporaryDirectory() as directory:
            args = start.bind(start.START, {"project_handle":PROJECT, "program_handle":PROGRAM},
                              capture(directory), ACTOR, RAW)
            same_hour, observed = stock(active=True), native(active=True)
            verified = start.saved_checks(start.START, args, same_hour, observed=observed)
            self.assertTrue(verified["verified"])
            self.assertEqual(verified["phase"]["project_progress"], 0)

            wrong = deepcopy(same_hour)
            wrong["countries"][ACTOR]["program_status"]["project_pool"]["project"]["sp_air_jet_engine"]["start"] = True
            self.assertFalse(start.saved_checks(start.START, args, wrong, observed=observed)["checks"]["exact_project_only"])

            wrong = deepcopy(observed)
            wrong["breakthrough_balances_raw"]["specialization_air"] += 1
            self.assertFalse(start.effect(start.START, args, wrong))

            later = stock(active=True, date="1939.12.7.8", actor="GER")
            self.assertFalse(start.saved_retention(start.START, args, same_hour, verified_target=verified["target"]))
            self.assertTrue(start.saved_retention(start.START, args, later, verified_target=verified["target"]))
            self.assertTrue(start.effect(start.START, args, native(active=True, date=RAW+1),
                                         after_clock=True, verified_target=verified["target"]))
