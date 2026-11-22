"""Opt-in player tools: consult, inspect, propose, then seal a decision."""
import copy
import json
from pathlib import Path

from player_incidents import record_issue, write_program_notes


ACTIVE_POLICY = (
    "本轮要主动推进国家收益：检查闲置科研/国策、生产与建设、训练、部署和外交机会，选择最值得做的事。"
    "不行动会付出机会成本；不能只因没有战斗或敌情未全就等待。已有有效命令不必重发，"
    "但仍应寻找其他领域的收益；actions=[]须比较可行替代方案，说明等待的具体收益和复议时间。"
    "当前能力由运行时观察、查询和提议回执确定，旧攻略中的接口范围不限制本轮已启用能力。"
    "有明确游戏目标就使用已提供的工具查询或提议，让正常游戏资格检查回答能否执行；"
    "目录是发现目标的入口，不是要等待系统主动开放的许可。真实对象ID从观察或查询取得。"
    "提议失败会把原因返回给你，并记入节目问题单；据此换目标或调整，不把接口问题解释成对手动机。"
)


def settings(show):
    from deployment_objectives import validate_deployment_objectives
    validate_deployment_objectives(show.get('deployment_objectives'))
    if type(show.get("march_support", False)) is not bool:
        raise ValueError("march_support must be boolean")
    value = show.get("active_player_tools", False)
    if type(value) is not bool:
        raise ValueError("active_player_tools must be boolean")
    rounds = show.get("player_tool_rounds", 4)
    if type(rounds) is not int or not 2 <= rounds <= 6:
        raise ValueError("player_tool_rounds must be 2..6")
    from strategy_coach import validate_coach_config
    coach = validate_coach_config(show.get("strategy_coach"))
    if coach.get("enabled") and not value:
        raise ValueError("strategy_coach requires active_player_tools")
    return {"enabled": value, "rounds": rounds, "coach": coach}


def prompt_contract(show):
    cfg = settings(show)
    if not cfg["enabled"]:
        return ""
    text = (ACTIVE_POLICY + f" 工具阶段最多{cfg['rounds']}轮，可先查目录、再用查到的目标提议，"
            "查询不消耗唯一的候选提议机会。本轮最多一批原生候选提议；可以同一批提出多个动作。"
            "工具请求是{queries:[...],proposals:[{type,args},...],coach_questions:[问题字符串,...]}，"
            "只保留实际使用的字段；最终仍按原密封决定格式输出。")
    if cfg["coach"].get("enabled"):
        text += (f" 你可向攻略顾问问最多{cfg['coach']['max_questions_per_turn']}个问题，零问也可。"
                 "顾问只收到攻略知识和你写的问题，不知道本场存档、对手、候选或接口；"
                 "请主动在问题中概括必要的游戏条件，问可做的事、预期收益和取舍。建议不是军令。")
    else:
        text += " 攻略顾问未启用，不使用coach_questions。"
    if show.get('deployment_objectives') or show.get('march_support'):
        text += (" 本国own_turn_agenda中的部署任务优先于常规科研告警：按指定真实师、目标省份和截止日期推进。"
                 "位置、路径和到达分开；有效路径仍在执行就不重复下令，只有全部指定师实际到达且停驻才能写完成。"
                 "未到期不必每轮移动，到期未完成据实说明；正常API拒绝会返回本人，据此调整。"
                 "已知议程中的真实师号和目标省份可直接用于proposals，无需先遍历actions目录。"
                 "可在同一条工具JSON中查询尚缺的信息并提议已有依据的部署；同批查询结果要等下一轮才能使用。"
                 "尽早提议关键任务，给反馈核查留出工具轮次，不必查完所有经营领域才提议。"
                 "只有最终actions须复制完整候选，提议的目标参数可来自本轮观察、查询或议程；守卫由软件补齐。"
                 "无法证明现成候选推进目标时，不用无关调动凑动作；据实说明剩余任务。")
    if show.get('march_support'):
        text += (" 指定部队in_transit时至少主动检查own_turn_agenda.march_support中的空军、现有补给中心和铁路/补给建设。"
                 "沿真实缺口和截止日期选择有收益的保障或修复；没有证据先按需query，无法执行或无收益可说明。"
                 "有效部署路径、空军任务、中心档位和建设不重复；不为凑动作无益耗油或每轮乱建铁路。"
                 "没有特工或油料优先权接口；只能提议运行时发现的真实能力，不自动下令。")
    return text


def _deployment_stage_task(base_task, *, final_only, proposal_used):
    if final_only:
        stage = ("当前工具阶段已结束。只回复最终密封JSON：{identity:本国identity,actions:[完整合法候选],reason:理由}。"
                 "不要返回queries、proposals或coach_questions。下文列出的查询/提议协议是此前工具阶段的说明，当前不再开放。\n")
    else:
        stage = ("当前是活动工具阶段，本条回复二选一，直接输出一个JSON对象，不要混用：\n"
                 "A. 工具请求：{queries:[...],proposals:[{type,args},...],coach_questions:[问题字符串,...]}，只保留实际使用的字段。\n"
                 "B. 信息已足够时提交最终密封决定：{identity:本国identity,actions:[完整合法候选],reason:理由}。\n"
                 "A是直接回复的JSON，由软件执行并返回反馈，不需要也不依赖平台function工具。"
                 "只要tool_budget仍允许，就能请求相应查询或提议；尚未查询不等于接口不可用。\n")
        if proposal_used:
            stage += "本轮提议批次已使用；只能继续预算内查询/咨询或提交最终决定，不再提交proposals。\n"
        else:
            stage += ("可同批查询与提议：已有真实师号和目标省份就可提议，缺少的信息再查询；"
                      "同批查询结果下一轮才可用于新参数。尽早提议关键部署，留出反馈核查轮次，无需遍历全actions目录。\n")
    return (stage + "下列任务中的提交密封决定、逐字复制候选和不自行拼参数等要求，只约束最终actions；"
            "不禁止工具阶段按已提供协议填写queries或proposals目标参数。"
            "本轮观察、查询和own_turn_agenda中的真实对象与目标均可作为提议依据，软件补齐守卫并正常检查。"
            "其他身份、权限、动作数量和事实约束仍适用，不用无关候选凑动作。\n\n原任务与能力约束：\n" + base_task)


def complete_active_turn(directory, label, config, messages, observed, show, proposal_handler,
                         observation_sink, *, complete, project, targets, fit):
    """One proposal batch retains existing native proposal/audit contracts.

    Pure queries and up to two coach questions can precede that batch. Calls are
    persisted individually, so resume replays identical inputs instead of sampling.
    """
    from native_information import query_bundle
    from native_proposals import validate_proposals, proposal_delivery
    from strategy_coach import validate_questions, ask_coach
    cfg = settings(show)
    tag = observed["country"]
    directory = Path(directory)
    current = observed
    base_messages = copy.deepcopy(messages)
    base_payload = json.loads(base_messages[1]["content"])
    base_task = base_payload["task"]
    history, advice, issues = [], [], []
    proposal_result = None
    proposal_used = False
    question_count = 0

    def save(path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")

    def report(stage, message, key, **kwargs):
        row = record_issue(directory, tag, stage, message, key=key, **kwargs)
        issues.append(row)
        write_program_notes(directory)

    for number in range(cfg["rounds"] + 1):
        final_only = number == cfg["rounds"]
        call_label = label if final_only else f"player_tools_{tag}_{number + 1}"
        payload = copy.deepcopy(base_payload)
        payload["own_observation"] = project(current, "decision")
        if show.get('deployment_objectives') or show.get('march_support'):
            from turn_agenda import build_turn_agenda
            payload['own_turn_agenda'] = build_turn_agenda(current, show)
        payload["own_observation"]["proposal_targets"] = targets(current)
        payload["own_tool_history"] = copy.deepcopy(history)
        payload["own_strategy_advice"] = copy.deepcopy(advice)
        payload["own_interface_issues"] = copy.deepcopy(issues)
        if proposal_result is not None:
            payload["own_proposal_results"] = proposal_result
        remaining = max(0, cfg["coach"].get("max_questions_per_turn", 0) - question_count)
        payload["tool_budget"] = {"remaining_tool_rounds": cfg["rounds"] - number,
                                  "coach_questions_remaining": remaining,
                                  "proposal_batch_remaining": int(not proposal_used)}
        payload["task"] = base_task + (
            " 工具阶段结束，现在提交最终密封决定，不返回工具请求。" if final_only else
            " 可继续查询、咨询攻略或提交本轮的一批候选提议；已足够就直接提交最终密封决定。")
        if show.get('deployment_objectives') or show.get('march_support'):
            payload['task'] = _deployment_stage_task(base_task, final_only=final_only, proposal_used=proposal_used)
            if 'action_menu_notice' in payload['own_observation']:
                payload['own_observation']['action_menu_notice'] = (
                    '以下复制限制仅适用于最终actions，不限制用真实目标参数提交proposals。' +
                    payload['own_observation']['action_menu_notice'])
        continuation = copy.deepcopy(base_messages)
        continuation[1]["content"] = json.dumps(payload, ensure_ascii=False)
        continuation = fit(continuation)
        record = complete(directory, call_label, config, continuation,
                          "decision" if final_only else "player_tools", tag, True)
        record.update(record_kind="actual_model_call", actual_model_call=True)
        save(directory / "model_calls" / (call_label + ".json"), record)
        response = record.get("response")
        tool_keys = {"queries", "proposals", "coach_questions"}
        is_tool = isinstance(response, dict) and bool(tool_keys & set(response))
        if not is_tool:
            if not final_only:
                final = copy.deepcopy(record)
                final.update(phase="decision", record_kind="derived_decision", actual_model_call=False,
                             derived_from={"model_call": call_label,
                                           "response_id": record.get("metadata", {}).get("response_id")})
            else:
                final = record
            final["player_tools_contract"] = "iron.active-player.v1"
            final["tool_rounds"] = [row["source_model_call"] for row in history]
            if proposal_result is not None:
                final["proposal_round"] = "native_proposals/" + tag + ".json"
            save(directory / "model_calls" / (label + ".json"), final)
            return final
        if final_only:
            report("tool_budget", "工具阶段结束后仍返回工具请求；未形成可执行的最终决定。", "budget", status="blocked")
            raise ValueError("player did not submit a final decision after tool feedback")
        entry = {"source_model_call": call_label, "request": copy.deepcopy(response), "results": {}}
        history.append(entry)
        if set(response) - tool_keys or not any(response.values()):
            report("request", "工具请求格式错误：只使用queries、proposals、coach_questions。", f"round{number + 1}.schema")
            entry["results"]["error"] = issues[-1]["message"]
            continue
        if "coach_questions" in response:
            try:
                questions = validate_questions(response["coach_questions"], remaining=remaining)
                if not cfg["coach"].get("enabled"):
                    raise ValueError("攻略顾问未启用")
                for question in questions:
                    question_count += 1
                    prior_failure = directory / "interface_issues" / f"{tag}.coach{question_count}.json"
                    if prior_failure.exists():
                        old = json.loads(prior_failure.read_text(encoding="utf-8"))
                        issues.append(old)
                        continue
                    try:
                        advice.append(ask_coach(directory, tag, question, question_count, cfg["coach"], complete=complete))
                    except (ValueError, RuntimeError, OSError) as error:
                        # A failed consultation consumes its slot, not a game order.
                        report("strategy_coach", str(error), f"coach{question_count}", status="failed")
                entry["results"]["coach_calls"] = question_count
            except ValueError as error:
                report("strategy_coach", str(error), f"round{number + 1}.quota")
        if "queries" in response:
            try:
                entry["results"]["queries"] = query_bundle(current, response["queries"], maneuver_review=show.get("maneuver_review", False))
            except (ValueError, KeyError, TypeError) as error:
                report("query", str(error), f"round{number + 1}.query")
        if "proposals" in response:
            try:
                if proposal_used:
                    raise ValueError("本轮候选批次已使用；现有已接受候选仍可选择")
                proposals = validate_proposals(response["proposals"])
            except (ValueError, TypeError) as error:
                report("proposal_schema", str(error), f"round{number + 1}.proposal")
                continue
            if proposals:
                if proposal_handler is None:
                    report("proposal", "当前流程未提供原生候选构造入口。", f"round{number + 1}.unavailable")
                    continue
                proposal_used = True
                try:
                    built = proposal_handler(directory, tag, proposals, current)
                except Exception as error:
                    report("proposal_transport", str(error), f"round{number + 1}.transport", status="blocked")
                    # Current-game control/receipt may be unresolved; stop the
                    # affected stage, not silently turn a failed build into success.
                    raise
                current = built["observation"]
                if observation_sink is not None:
                    observation_sink[tag] = current
                proposal_result = proposal_delivery(built["results"])
                entry["results"]["proposals"] = proposal_result
                # Bind this one batch to its actual later source call for replay.
                path = directory / "native_proposals" / (tag + ".json")
                if path.exists():
                    source = json.loads(path.read_text(encoding="utf-8"))
                    source["source_model_call"] = call_label
                    save(path, source)
                for i, row in enumerate(built["results"].get("results", [])):
                    if row.get("status") != "built":
                        report("proposal_legality", row.get("reason") or row.get("error") or "候选未通过正常游戏检查",
                               f"round{number + 1}.candidate{i + 1}", details=row)
    raise AssertionError("unreachable player tool loop")
