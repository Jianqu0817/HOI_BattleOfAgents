from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

import native_navy_exercise as navy


GER, DATE, RAW = "GER", "1936.1.1.15", 60759374
TASK, FLEET, SHIP = "0x3900000033", "0x10000003d", "0x3700000033"


def snapshot(mission=0, *, raw=RAW, path=(), shift=False):
    task = {
        "task_force_handle":TASK, "fleet_handle":FLEET,
        "location":6389, "fleet_home":241, "mission":mission, "until_regular":shift,
        "own_port":True, "detached":False, "repair_state":0, "repair_target":0,
        "path":list(path), "fleet_regions":[],
        "can_start":mission in (0, 8) and not shift and not path, "can_stop":mission == 7 and not shift,
        "ships":[{"handle":SHIP,"hp_raw":10000000,"max_hp_raw":10000000,"damage_raw":0}],
    }
    return {
        "ok":True,"operation":navy.OPERATION,"scope":navy.SCOPE,"paused":True,"played":True,
        "country":GER,"date_raw":raw,"tasks":[task],
    }


def saved(view, *, date=DATE):
    return {"date":date, "navy_exercise_private":{
        "player":GER, "tasks":navy._native_stock(view),
        "telemetry":{"fuel":297227.665,"fuel_cost":0,"navy_experience":None},
    }}


def seal(directory, view):
    capabilities = dict.fromkeys(("ok","ready","normal_command_queue",*navy.FEATURES.values()),True)
    capabilities.update(operation=navy.OPERATION,training_mission=7,hold_mission=0,shift_supported=False)
    ref = navy.write_evidence(saved(view),GER,RAW,Path(directory)/"normal_save_fields.json")
    return {"capabilities":capabilities,"state":view,"private_evidence":ref}


class NavyExerciseTests(TestCase):
    def test_regular_training_and_hold_have_distinct_start_states(self):
        with TemporaryDirectory() as directory:
            block = seal(directory,snapshot())
            target = {"task_force_handle":TASK}
            args = navy.bind(navy.START,target,block,GER,RAW)
            self.assertEqual(navy.payload(GER,navy.START,args,build=True),
                             (navy.OPERATION,f"buildStart GER {RAW} {FLEET} {TASK} 6389"))
            with self.assertRaisesRegex(ValueError,"ongoing ordinary"):
                navy.bind(navy.STOP,target,block,GER,RAW)
            wrong = snapshot(7,shift=True)
            self.assertEqual(navy.collections({"state":wrong},GER,RAW),[])
            # A native Shift flag cannot be laundered by a positive UI gate.
            wrong["tasks"][0]["can_stop"] = True
            with self.assertRaisesRegex(ValueError,"invalid exercise"):
                navy.state(wrong,GER,RAW)

    def test_parked_task_force_can_start_without_changing_mission_first(self):
        with TemporaryDirectory() as directory:
            parked = snapshot(8)
            args = navy.bind(navy.START,{"task_force_handle":TASK},seal(directory,parked),GER,RAW)
            observed = snapshot(7)
            self.assertEqual(navy.retention_target(navy.START,args,observed)["mission"],7)
            parked["tasks"][0]["fleet_regions"] = [25]
            with self.assertRaisesRegex(ValueError,"invalid exercise"):
                navy.state(parked,GER,RAW)

    def test_verified_mission_may_schedule_route_but_not_change_ships_while_paused(self):
        with TemporaryDirectory() as directory:
            args = navy.bind(navy.STOP,{"task_force_handle":TASK},seal(directory,snapshot(7)),GER,RAW)
            now = snapshot(0,path=[90,6389])
            record = navy.saved_checks(navy.STOP,args,saved(now),observed=now)
            self.assertTrue(record["verified"])
            self.assertEqual(record["observed_route"]["path"],[90,6389])
            self.assertFalse(navy.saved_retention(navy.STOP,args,saved(now),verified_target=record["target"]))
            later = snapshot(0,raw=RAW+1,path=[6389])
            self.assertTrue(navy.saved_retention(navy.STOP,args,saved(later,date="1936.1.1.16"),
                                                 verified_target=record["target"]))
            damaged = deepcopy(now)
            damaged["tasks"][0]["ships"][0]["hp_raw"] -= 100000
            self.assertFalse(navy.effect(navy.STOP,args,damaged))
            with self.assertRaisesRegex(ValueError,"matching save differs"):
                navy.saved_checks(navy.STOP,args,saved(now),observed=damaged)
