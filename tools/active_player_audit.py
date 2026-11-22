"""Offline reconstruction of the opt-in inspect/consult/propose player path."""
import copy
import json
from pathlib import Path
import shutil
import tempfile


def audit_active_player(audit, trial, country, config, show, base, final_observed, calls, prefix):
    from active_player import complete_active_turn, _deployment_stage_task
    from model_trial import fit_player_prompt, native_proposal_targets, validate_json_repair
    from native_information import information_brief
    from native_proposals import proposal_delivery
    from showrunner import model_settings, player_prompt_limits
    trial = Path(trial)
    frozen_base = base
    public = []
    if any(show.get(k) for k in ('deal_gavel', 'backstage_gm', 'war_milestone')):
        from show_context import deal_show, with_show_events
        public = json.loads((trial / 'public_diplomacy.json').read_text(encoding='utf-8'))
        show = deal_show(show, public, base['turn_id'], list(show.get('profiles', {})) or [country])
    first = calls.get(f"player_tools_{country}_1", {})
    used = set()
    try:
        if first.get("country") != country or first.get("phase") != "player_tools":
            raise ValueError("missing initial active-player request")
        # Later requests may add only reconstructed local query/advice/build data.
        messages = first.get('base_messages', first["messages"])
        payload = json.loads(messages[1]["content"])
        agenda = show.get("turn_agendas", {}).get(country)
        if (payload.get("own_turn_agenda") != agenda if agenda is not None else "own_turn_agenda" in payload):
            raise ValueError("active-player own agenda differs")
        if show.get('deployment_objectives') or show.get('march_support'):
            marker = '\n\n原任务与能力约束：\n'
            stage, separator, base_task = payload['task'].partition(marker)
            if not separator or payload['task'] != _deployment_stage_task(
                    base_task, final_only=False, proposal_used=False):
                raise ValueError('active-player initial deployment task differs')
            payload['task'] = base_task
        else:
            suffix = " 可继续查询、咨询攻略或提交本轮的一批候选提议；已足够就直接提交最终密封决定。"
            if not payload["task"].endswith(suffix):
                raise ValueError("active-player initial task differs")
            payload["task"] = payload["task"][:-len(suffix)]
        payload.pop("own_tool_history", None)
        payload.pop("own_strategy_advice", None)
        payload.pop("own_interface_issues", None)
        payload.pop("tool_budget", None)
        initial = copy.deepcopy(messages)
        initial[1]["content"] = json.dumps(payload, ensure_ascii=False)

        def replay(directory, label, model, expected_messages, phase, tag, require_settings):
            actual = calls.get(label)
            if (actual is None or actual.get("country") != tag
                    or actual.get('base_messages', actual.get("messages")) != expected_messages):
                raise ValueError("active-player source/input mismatch: " + label)
            if actual.get('format_repair'):
                validate_json_repair(trial, label, actual, expected_messages, model)
            if actual.get("request_config") != model_settings(model):
                raise ValueError("active-player model configuration differs: " + label)
            if actual.get("phase") != phase:
                raise ValueError("active-player phase differs: " + label)
            used.add(label)
            return copy.deepcopy(actual)

        def build(directory, tag, proposals, observed):
            path = trial / "native_proposals" / (tag + ".json")
            record = json.loads(path.read_text(encoding="utf-8"))
            if (record.get("base_observation") != observed or record.get("proposals") != proposals):
                raise ValueError("active-player proposal source differs")
            return {"observation": copy.deepcopy(record["proposed_observation"]), "results": record}

        def project(current, phase):
            from battle_review_brief import project as battle_project
            from show_context import with_show_events
            projected = with_show_events(current, show, public)
            result = information_brief(projected, phase, maneuver_review=show.get("maneuver_review", False))
            return battle_project(result, projected, phase, show, intent=payload.get("own_pre_diplomacy_intent"),
                                  operation=payload.get("own_operation_plan"))

        def fit(messages):
            if show.get("player_prompt_bytes"):
                maximum, trim = player_prompt_limits(show, config["model"])
                return fit_player_prompt(messages, maximum, trim)
            return messages

        with tempfile.TemporaryDirectory(prefix="iron-active-audit-") as folder:
            root = Path(folder)
            for name in ("interface_issues", "native_proposals"):
                if (trial / name).exists():
                    shutil.copytree(trial / name, root / name)
            sink = {country: frozen_base}
            final = complete_active_turn(root, "decision_" + country, config, initial,
                base, show, build, sink, complete=replay, project=project,
                targets=native_proposal_targets, fit=fit)
            original = calls["decision_" + country]
            if final["response"] != original["response"] or sink[country] != final_observed:
                raise ValueError("active-player final response/observation differs")
            for key in ("record_kind", "actual_model_call", "derived_from", "player_tools_contract", "tool_rounds"):
                if final.get(key) != original.get(key):
                    raise ValueError("active-player decision receipt differs: " + key)
        expected = {label for label, record in calls.items() if record.get("country") == country
                    and record.get("phase") in ("player_tools", "strategy_coach")}
        if used - {"decision_" + country} != expected:
            raise ValueError("unaccounted active-player or coach calls")
        audit.add(prefix + ":active_player_reconstruction:" + country, True)
        return True
    except (OSError, ValueError, RuntimeError, KeyError, TypeError) as error:
        audit.add(prefix + ":active_player_reconstruction:" + country, False, detail=str(error))
        return False
