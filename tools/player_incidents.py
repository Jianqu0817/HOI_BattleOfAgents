"""Durable player-visible interface feedback and audience production notes."""
import json
import re
import threading
from datetime import datetime, timezone
from pathlib import Path


EXECUTION_NOTICE = "原生执行未确认为完成，停止受影响阶段，等待原回执核对"
_NOTES_LOCK = threading.RLock()


def _write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def _error_details(error):
    source = None
    trace = error.__traceback__ if isinstance(error, BaseException) else None
    while trace is not None:
        source = {"file": trace.tb_frame.f_code.co_filename,
                  "function": trace.tb_frame.f_code.co_name, "line": trace.tb_lineno}
        trace = trace.tb_next
    return {"category": type(error).__name__, "source": source, "message": str(error)}


def _own_execution_receipts(trial, tag):
    execution = trial.parent.parent / "native_turns" / trial.name
    path = execution / "audience_facts.jsonl"
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            # An interrupted append is not an execution receipt.
            continue
        if not isinstance(row, dict) or row.get("country") != tag or row.get("event") != "action_effect":
            continue
        # Never relay free-form error/observed payloads from the shared event log.
        fields = {key: row[key] for key in ("queue_acknowledged", "effect_verified", "atomic", "member_count")
                  if key in row and type(row[key]) in (bool, int)}
        action = row.get("action")
        if isinstance(action, dict) and isinstance(action.get("id"), str):
            fields["action_id"] = action["id"]
        rows.append(fields)
    return rows


def notify_execution_failure(trial, tags, error, model_configs, *, complete):
    """Acknowledge an interruption privately; never resubmit orders or retry models."""
    trial = Path(trial)
    audience_path = trial / "audience_interface_issues" / "execution_failure.json"
    audience = (json.loads(audience_path.read_text(encoding="utf-8")) if audience_path.exists() else
                {"visibility": "audience_only", "stage": "native_execution", "status": "interrupted",
                 "errors": [], "notification_errors": {},
                 "follow_up": "保留封存军令与原执行回执；由原生接口负责人核对已执行范围后决定接续。"})
    details = _error_details(error)
    if details not in audience["errors"]:
        audience["errors"].append(details)
    _write(audience_path, audience)
    results = {}
    for tag in tags:
        if not isinstance(tag, str) or not re.fullmatch(r"[A-Z]{3}", tag):
            raise ValueError("invalid execution feedback country")
        label = "execution_feedback_" + tag
        path = trial / "interface_notifications" / (label + ".json")
        if path.exists():
            state = json.loads(path.read_text(encoding="utf-8"))
            if state["status"] == "pending":
                state["status"] = "notification_unconfirmed"
                _write(path, state)
            results[tag] = state
            continue
        record_issue(trial, tag, "native_execution", EXECUTION_NOTICE, key="execution_interrupted",
                     status="execution_unconfirmed",
                     details={"source": "native_execution", "follow_up": "核对原回执，不重发军令。"})
        state = {"country": tag, "status": "pending", "source_model_call": label,
                 "visibility": "player_private"}
        _write(path, state)
        try:
            request_path = trial / "requests" / (tag + ".json")
            request = json.loads(request_path.read_text(encoding="utf-8")) if request_path.exists() else None
            messages = [{"role": "system", "content":
                         "你收到本国原生接口的中断通知。只确认知情，不重发或修改军令，不执行任何动作。"
                         "封存请求仅供了解自己此前提交的内容，不是重新执行指令。只输出 JSON：{\"acknowledged\":true}。"},
                        {"role": "user", "content": json.dumps(
                            {"country": tag, "sealed_request": request,
                             "own_execution_receipts": _own_execution_receipts(trial, tag),
                             "notice": EXECUTION_NOTICE}, ensure_ascii=False)}]
            record = complete(trial, label, model_configs[tag], messages, "interface_feedback", tag, True)
            if record.get("response") != {"acknowledged": True} or type(record["response"]["acknowledged"]) is not bool:
                raise ValueError("interface feedback must only acknowledge the interruption")
            state.update(status="acknowledged", acknowledged=True)
        except Exception as notification_error:
            state.update(status="notification_failed", acknowledged=False)
            audience["notification_errors"][tag] = _error_details(notification_error)
            _write(audience_path, audience)
        _write(path, state)
        results[tag] = state
    write_program_notes(trial)
    return results


def record_issue(directory, country, stage, message, *, key, status="rejected", details=None):
    if not re.fullmatch(r"[A-Z]{3}", country) or not re.fullmatch(r"[A-Za-z0-9_.-]+", key):
        raise ValueError("invalid issue country/key")
    path = Path(directory) / "interface_issues" / f"{country}.{key}.json"
    row = {"schema": "iron.player-interface-issue.v1", "id": f"{country}.{key}",
           "country": country, "stage": stage, "status": status, "message": str(message),
           "visibility": "player_private", "details": details}
    if path.exists():
        old = json.loads(path.read_text(encoding="utf-8"))
        if {k: v for k, v in old.items() if k != "recorded_at"} != row:
            raise ValueError("existing interface issue differs: " + row["id"])
        return old
    row["recorded_at"] = datetime.now(timezone.utc).isoformat()
    _write(path, row)
    return row


def own_issues(directory, country):
    return [json.loads(p.read_text(encoding="utf-8"))
            for p in sorted((Path(directory) / "interface_issues").glob(country + ".*.json"))]


def write_program_notes(directory):
    """Available even when a failed turn has no completed result/episode yet."""
    with _NOTES_LOCK:
        return _write_program_notes(directory)


def _write_program_notes(directory):
    directory = Path(directory)
    rows = [json.loads(p.read_text(encoding="utf-8"))
            for p in sorted((directory / "interface_issues").glob("*.json"))]
    text = ["# 接口插曲与待处理问题", "", "后期节目资料，含本国私有操作；不回灌现场主持或对手。",
            "正常资格拒绝与接口异常按状态区分；拒绝不自动算程序缺陷。", ""]
    for row in rows:
        text += [f"## {row['id']}｜{row['stage']}｜{row['status']}",
                 f"对象：{row['country']}；时间：{row['recorded_at']}", "", row["message"], "",
                 "处理：未确认执行的动作不写作成功；反馈是否送达以独立通知状态为准。后续处理回到对应接口负责人。", ""]
        if row.get("details"):
            text += ["来源与后续：" + json.dumps(row["details"], ensure_ascii=False), ""]
    for path in sorted((directory / "audience_interface_issues").glob("*.json")):
        row = json.loads(path.read_text(encoding="utf-8"))
        text += ["## 原生执行中断｜后期专用", "", "类别：执行中断，需按原错误区分资格拒绝、接口异常或流程问题。", ""]
        for error in row.get("errors", []):
            text += [f"原错误类别：{error['category']}", "来源：" + json.dumps(error["source"], ensure_ascii=False),
                     "", error["message"], ""]
        text += ["处理：" + row["follow_up"], ""]
        for tag, error in row.get("notification_errors", {}).items():
            text += [f"{tag} 通知失败：{error['category']}｜{error['message']}", ""]
    for path in sorted((directory / "interface_notifications").glob("*.json")):
        row = json.loads(path.read_text(encoding="utf-8"))
        text += [f"通知状态：{row['country']}｜{row['status']}", ""]
    (directory / "节目接口问题单.md").write_text("\n".join(text), encoding="utf-8")
    return rows
