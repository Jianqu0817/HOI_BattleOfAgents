from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

import native_scientific_project_stop_restart as lifecycle
import test_native_scientific_project_start as fixture


ACTOR, RAW = fixture.ACTOR, fixture.RAW
SELECTION = {"program_handle":fixture.PROGRAM, "project_handle":fixture.PROJECT}


def native(phase, date_raw=RAW):
    state = fixture.native(active=True, date=date_raw)
    state.update(operation=lifecycle.OPERATION, scope=lifecycle.SCOPE)
    facility = state["programs"][0]
    facility.pop("candidates")
    project = facility["active_project"]
    project.pop("attached_program_handle")
    project.update(
        phase=phase, phase_code=lifecycle.PHASES[phase],
        can_stop=phase == "prototype", can_restart=phase == "stopping",
        stop_days_remaining=10 if phase == "stopping" else None,
        stopping_progress_raw=0 if phase == "stopping" else None,
    )
    return state


def saved(phase, *, date=fixture.DATE):
    stock = fixture.stock(active=True, date=date)
    project = stock["countries"][ACTOR]["program_status"]["project_pool"]["project"][fixture.KEY]
    project["progress"].update(
        current_state=lifecycle.PHASES[phase], stopping_state={"phase_progress":0},
        prototype_state={"project_progress":8, "iterations":2, "phase_progress":15.25},
    )
    return stock


def frozen(directory, phase):
    caps = dict.fromkeys(("ok", "ready", "normal_command_queue", *lifecycle.FEATURES.values()), True)
    caps["operation"] = lifecycle.OPERATION
    return {
        "state":native(phase), "capabilities":caps,
        "private_evidence":lifecycle.write_evidence(saved(phase), ACTOR, RAW, Path(directory)/f"{phase}.json"),
    }


class ProjectPhaseTests(TestCase):
    def test_distinguishes_stop_in_progress_from_restart_and_stopped(self):
        with TemporaryDirectory() as directory:
            for old, kind, disallowed in (
                ("prototype", lifecycle.STOP, lifecycle.RESTART),
                ("stopping", lifecycle.RESTART, lifecycle.STOP),
            ):
                block = frozen(directory, old)
                args = lifecycle.bind(kind, SELECTION, block, ACTOR, RAW)
                self.assertEqual(lifecycle.payload(ACTOR, kind, args, build=True)[1].split()[0],
                                 "build" + lifecycle.ACTIONS[kind].capitalize())
                self.assertEqual(lifecycle.collections(block, ACTOR, RAW)[0]["available_action"], kind)
                with self.assertRaisesRegex(ValueError, "phase offered by the stock button"):
                    lifecycle.bind(disallowed, SELECTION, block, ACTOR, RAW)
            stopped = frozen(directory, "stopped")
            self.assertIsNone(lifecycle.collections(stopped, ACTOR, RAW)[0]["available_action"])

    def test_stop_and_restart_retain_paid_prototype_and_require_a_new_hour_for_retention(self):
        with TemporaryDirectory() as directory:
            for old, kind in (("prototype", lifecycle.STOP), ("stopping", lifecycle.RESTART)):
                next_phase = lifecycle.AFTER_PHASE[kind]
                args = lifecycle.bind(kind, SELECTION, frozen(directory, old), ACTOR, RAW)
                observed = native(next_phase)
                stock = saved(next_phase)
                proof = lifecycle.saved_checks(kind, args, stock, observed=observed)
                self.assertTrue(proof["verified"])
                self.assertEqual(proof["phase"]["phase_progress"], 15.25)
                self.assertFalse(lifecycle.saved_retention(kind, args, stock, verified_target=proof["target"]))
                self.assertTrue(lifecycle.saved_retention(kind, args, saved(next_phase, date="1939.12.7.8"),
                                                          verified_target=proof["target"]))
                wrong = native(next_phase)
                wrong["breakthrough_balances_raw"]["specialization_air"] -= 10000
                self.assertFalse(lifecycle.effect(kind, args, wrong))
                project = stock["countries"][ACTOR]["program_status"]["project_pool"]["project"][fixture.KEY]
                project["progress"]["prototype_state"]["iterations"] = 0
                lost = lifecycle.saved_checks(kind, args, stock, observed=observed)
                self.assertFalse(lost["checks"]["prototype_progress_retained"])
