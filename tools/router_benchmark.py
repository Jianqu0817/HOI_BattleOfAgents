"""Bounded live comparison of the three approved 4Router API entry points.

Authenticated traffic is limited to the exact host allowlist below. Run from
the repository root with tools/router_benchmark.py; --apply-best updates only
the base_url fields in the current GPT and Claude cast configs when both models
have enough successful samples at a candidate.
"""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timezone
import argparse
import json
import math
from pathlib import Path
import re
import statistics
import time
from urllib.parse import urlsplit, urlunsplit
import urllib.error
import urllib.request


ROOT = Path(__file__).resolve().parents[1]
HOSTS = ("4router.ai", "api.4router.net", "hk.4router.net")
ALLOWED_HOSTS = frozenset(HOSTS)
MODEL_SPECS = {
    "gpt": {"config_file": "model.cast.gpt.json", "requested_model": None},
    "claude_sonnet_5_5": {
        "config_file": "model.cast.claude.json",
        "requested_model": "claude-sonnet-5-5",
    },
}
MESSAGES = [
    {"role": "system", "content": '仅返回一个 JSON 对象，字段恰为 {"ok":true,"text":"ready"}。不要添加解释。'},
    {"role": "user", "content": '按指定格式回复，text 必须是 "ready"。'},
]
SAMPLE_MAX_TOKENS = 64
DEFAULT_TIMEOUT_SECONDS = 18
DEFAULT_ROUNDS = 3
DEFAULT_INTERVAL_SECONDS = 60
DEFAULT_DURATION_SECONDS = 180


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def base_url_for(host):
    if host not in ALLOWED_HOSTS:
        raise ValueError("Authenticated API host is not in the approved allowlist")
    return f"https://{host}/v1"


class NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Expose unauthenticated redirects without following them."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class ApprovedRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Allow authenticated redirects only to HTTPS on the specified hosts."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urlsplit(newurl)
        target_host = (target.hostname or "").lower()
        if (target.scheme.lower() != "https" or target_host not in ALLOWED_HOSTS
                or target.port not in (None, 443)
                or target.username is not None or target.password is not None):
            raise urllib.error.URLError("blocked_authenticated_redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open_with(handler, request, timeout):
    opener = urllib.request.build_opener(handler)
    return opener.open(request, timeout=timeout)


def _safe_redirect_url(location):
    if not location:
        return None
    parsed = urlsplit(location)
    host = parsed.hostname or ""
    if not host:
        return parsed.path or location[:160]
    port = f":{parsed.port}" if parsed.port else ""
    return urlunsplit((parsed.scheme, host + port, parsed.path, "", ""))


def _probe_no_auth(host, path, timeout):
    url = f"https://{host}{path}"
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    started = time.monotonic()
    try:
        with _open_with(NoRedirectHandler(), request, timeout) as response:
            response.read(512)
            return {"host": host, "path": path, "status_code": response.status,
                    "elapsed_seconds": round(time.monotonic() - started, 3),
                    "redirect_location": None, "error_kind": None}
    except urllib.error.HTTPError as error:
        location = _safe_redirect_url(error.headers.get("Location")) if error.headers else None
        error.close()
        return {"host": host, "path": path, "status_code": error.code,
                "elapsed_seconds": round(time.monotonic() - started, 3),
                "redirect_location": location, "error_kind": None}
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        return {"host": host, "path": path, "status_code": None,
                "elapsed_seconds": round(time.monotonic() - started, 3),
                "redirect_location": None, "error_kind": type(error).__name__}


def _models_probe(host, api_key, timeout, requested_models):
    request = urllib.request.Request(
        base_url_for(host) + "/models",
        headers={"Authorization": "Bearer " + api_key, "Accept": "application/json"},
    )
    started = time.monotonic()
    try:
        with _open_with(ApprovedRedirectHandler(), request, timeout) as response:
            payload = response.read(262_145)
            ids = None
            if len(payload) <= 262_144:
                try:
                    value = json.loads(payload.decode("utf-8"))
                    rows = value.get("data", []) if isinstance(value, dict) else []
                    if isinstance(rows, list):
                        ids = {row.get("id") for row in rows if isinstance(row, dict)}
                except (UnicodeDecodeError, json.JSONDecodeError):
                    ids = None
            return {"host": host, "status_code": response.status,
                    "elapsed_seconds": round(time.monotonic() - started, 3),
                    "requested_models_listed": ({model: model in ids for model in requested_models}
                                                 if ids is not None else None),
                    "error_kind": None}
    except urllib.error.HTTPError as error:
        error.close()
        return {"host": host, "status_code": error.code,
                "elapsed_seconds": round(time.monotonic() - started, 3),
                "requested_models_listed": None, "error_kind": "http_error"}
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        return {"host": host, "status_code": None,
                "elapsed_seconds": round(time.monotonic() - started, 3),
                "requested_models_listed": None, "error_kind": type(error).__name__}


def _load_model_configs():
    import model_client

    configs = {}
    for alias, spec in MODEL_SPECS.items():
        with (ROOT / "configs" / spec["config_file"]).open(encoding="utf-8") as file:
            source = json.load(file)
        model = spec["requested_model"] or source["model"]
        if not model_client.api_key_from_environment(source["api_key_env"]):
            raise RuntimeError(f"Missing configured API key for {alias}; no network test was started")
        configs[alias] = {"source": source, "model": model}
    gpt_key_name = configs["gpt"]["source"]["api_key_env"]
    gpt_api_key = model_client.api_key_from_environment(gpt_key_name)
    return configs, gpt_api_key


def _request_config(source, model, base_url, timeout):
    config = deepcopy(source)
    config["base_url"] = base_url
    config["model"] = model
    config["timeout_seconds"] = timeout
    config["max_tokens"] = SAMPLE_MAX_TOKENS
    parameters = dict(config.get("request_parameters", {}))
    parameters["max_tokens"] = SAMPLE_MAX_TOKENS
    parameters["reasoning_effort"] = "low"
    config["request_parameters"] = parameters
    return config


def _error_status(error):
    match = re.match(r"Model HTTP (\d+):", str(error))
    return int(match.group(1)) if match else None


def _model_probe(host, alias, spec, timeout):
    import model_client

    config = _request_config(spec["source"], spec["model"], base_url_for(host), timeout)
    started = time.monotonic()
    try:
        value, metadata = model_client.complete(config, MESSAGES, attempts=1)
        status_code = 200
        valid = (isinstance(value, dict) and set(value) == {"ok", "text"}
                 and value.get("ok") is True and value.get("text") == "ready")
        return {
            "host": host, "model_alias": alias, "requested_model": metadata.get("requested_model", spec["model"]),
            "returned_model": metadata.get("returned_model"), "response_id": metadata.get("response_id"),
            "http_status": status_code, "success": bool(valid),
            "error_kind": None if valid else "unexpected_json_shape",
            "total_latency_seconds": round(time.monotonic() - started, 3),
            "client_elapsed_seconds": metadata.get("elapsed_seconds"),
            "finish_reason": metadata.get("finish_reason"),
            "usage": metadata.get("usage"),
        }
    except Exception as error:  # Persist category/status only; never response or auth details.
        metadata = getattr(error, "metadata", {})
        status_code = _error_status(error)
        if status_code is None and isinstance(metadata, dict):
            status_code = 200 if metadata.get("response_id") else None
        kind = ("http_error" if status_code is not None and status_code >= 400 else
                "invalid_json" if isinstance(error, model_client.ModelJSONError) else
                "incomplete_response" if isinstance(error, model_client.IncompleteModelError) else
                "transport_or_client_error")
        return {
            "host": host, "model_alias": alias, "requested_model": spec["model"],
            "returned_model": metadata.get("returned_model") if isinstance(metadata, dict) else None,
            "response_id": metadata.get("response_id") if isinstance(metadata, dict) else None,
            "http_status": status_code, "success": False, "error_kind": kind,
            "error_type": type(error).__name__,
            "total_latency_seconds": round(time.monotonic() - started, 3),
            "client_elapsed_seconds": metadata.get("elapsed_seconds") if isinstance(metadata, dict) else None,
            "finish_reason": metadata.get("finish_reason") if isinstance(metadata, dict) else None,
            "usage": metadata.get("usage") if isinstance(metadata, dict) else None,
        }


def latency_summary(values):
    values = sorted(float(value) for value in values if value is not None)
    if not values:
        return None
    p95_index = max(0, math.ceil(0.95 * len(values)) - 1)
    return {
        "n": len(values), "median_seconds": round(statistics.median(values), 3),
        "p95_seconds": round(values[p95_index], 3), "min_seconds": round(values[0], 3),
        "max_seconds": round(values[-1], 3), "range_seconds": round(values[-1] - values[0], 3),
        "population_stdev_seconds": round(statistics.pstdev(values), 3),
        "p95_method": "nearest_rank",
    }


def summarize(results):
    by_endpoint_model = {}
    by_host = {}
    for host in HOSTS:
        endpoint = {"host": host, "api_root": base_url_for(host), "models_probe": {}, "models": {}}
        host_samples = [row for row in results["api_calls"] if row["host"] == host]
        for alias in MODEL_SPECS:
            samples = [row for row in host_samples if row["model_alias"] == alias]
            success_latencies = [row["total_latency_seconds"] for row in samples if row["success"]]
            endpoint["models"][alias] = {
                "requested_model": samples[0]["requested_model"] if samples else None,
                "attempts": len(samples), "successes": sum(row["success"] for row in samples),
                "success_rate": (round(sum(row["success"] for row in samples) / len(samples), 3) if samples else 0.0),
                "http_status_counts": _status_counts(samples, "http_status"),
                "successful_latency": latency_summary(success_latencies),
                "all_attempt_latency": latency_summary([row["total_latency_seconds"] for row in samples]),
                "provider_reported_usage": _usage_summary(samples),
            }
        probes = [row for row in results["models_probes"] if row["host"] == host]
        endpoint["models_probe"] = {
            "attempts": len(probes), "status_counts": _status_counts(probes, "status_code"),
            "latency": latency_summary([row["elapsed_seconds"] for row in probes]),
        }
        combined_success = [row for row in host_samples if row["success"]]
        endpoint["combined"] = {
            "attempts": len(host_samples), "successes": len(combined_success),
            "success_rate": (round(len(combined_success) / len(host_samples), 3) if host_samples else 0.0),
            "http_status_counts": _status_counts(host_samples, "http_status"),
            "successful_latency": latency_summary([row["total_latency_seconds"] for row in combined_success]),
        }
        by_endpoint_model[host] = endpoint
        by_host[host] = endpoint["combined"]
    return {"by_endpoint_model": by_endpoint_model, "by_host": by_host}


def _status_counts(rows, key):
    counts = {}
    for row in rows:
        value = row.get(key)
        label = str(value) if value is not None else "no_response"
        counts[label] = counts.get(label, 0) + 1
    return counts


def _usage_summary(rows):
    totals = {}
    samples = 0
    for row in rows:
        usage = row.get("usage")
        if not isinstance(usage, dict):
            continue
        samples += 1
        for field in ("prompt_tokens", "completion_tokens", "total_tokens"):
            value = usage.get(field)
            if type(value) is int:
                totals[field] = totals.get(field, 0) + value
    return {"samples_with_usage": samples, **totals}


def _format_status_counts(counts):
    labels = {"no_response": "无HTTP响应"}
    return " / ".join(f"{labels.get(status, status)}×{count}" for status, count in sorted(counts.items())) or "无样本"


def choose_best_host(summary, rounds):
    required = math.ceil(2 * rounds / 3)
    eligible = []
    for host in HOSTS:
        endpoint = summary["by_endpoint_model"][host]
        models = endpoint["models"]
        if all(models[alias]["successes"] >= required for alias in MODEL_SPECS):
            eligible.append(host)
    if not eligible:
        return None
    def rank(host):
        endpoint = summary["by_endpoint_model"][host]
        latency = endpoint["combined"]["successful_latency"] or {}
        return (-endpoint["combined"]["successes"],
                latency.get("median_seconds", float("inf")),
                latency.get("p95_seconds", float("inf")),
                latency.get("range_seconds", float("inf")),
                HOSTS.index(host))
    return min(eligible, key=rank)


def apply_best_host(best_host):
    if best_host is None:
        return {"applied": False, "reason": "No endpoint met the per-model success threshold"}
    api_root = base_url_for(best_host)
    updates = []
    for alias, spec in MODEL_SPECS.items():
        path = ROOT / "configs" / spec["config_file"]
        original = path.read_text(encoding="utf-8")
        config = json.loads(original)
        previous = config["base_url"]
        config["base_url"] = api_root
        rendered = json.dumps(config, ensure_ascii=False, indent=2) + "\n"
        if rendered != original:
            path.write_text(rendered, encoding="utf-8")
        updates.append({"file": str(path.relative_to(ROOT)), "previous_base_url": previous,
                        "base_url": api_root, "changed": previous != api_root})
    return {"applied": True, "selected_host": best_host, "files": updates}


def _probe_round(round_number, scheduled_offset, configs, gpt_key, timeout):
    round_started_at = utc_now()
    tasks = []
    with ThreadPoolExecutor(max_workers=len(HOSTS) * (len(MODEL_SPECS) + 1)) as pool:
        for host in HOSTS:
            tasks.append(("models", host, None, pool.submit(
                _models_probe, host, gpt_key, timeout,
                [configs[alias]["model"] for alias in MODEL_SPECS])))
            for alias, spec in configs.items():
                tasks.append(("api", host, alias,
                              pool.submit(_model_probe, host, alias, spec, timeout)))
        collected = {"models_probes": [], "api_calls": []}
        for kind, host, alias, future in tasks:
            row = future.result()
            if kind == "models":
                collected["models_probes"].append(row)
            else:
                collected["api_calls"].append(row)
    return {"round": round_number, "scheduled_offset_seconds": scheduled_offset,
            "started_at_utc": round_started_at, "finished_at_utc": utc_now(), **collected}


def _report(results):
    summary = results["summary"]["by_endpoint_model"]
    lines = [
        "# 4Router API 入口对照（2026-11-12）", "",
        f"测试时间：{results['started_at_utc']} 至 {results['finished_at_utc']}；实际耗时 {results['duration_seconds']} 秒。",
        f"路径：{', '.join(results['protocol']['api_roots'])}。GET `/v1/models` 测 RTT，GPT POST `/v1/chat/completions`、Claude POST `/v1/messages`；三轮并发采样，计划起点为 0 / 60 / 120 秒。",
        "", "| 入口 | GPT-6.1-Terra | Claude Sonnet 5.5 | 两模型请求合计 | /v1/models RTT |",
        "|---|---|---|---|---|",
    ]
    for host in HOSTS:
        row = summary[host]
        metrics = []
        for alias in MODEL_SPECS:
            model = row["models"][alias]
            latency = model["successful_latency"]
            metrics.append(f"{model['successes']}/{model['attempts']} 成功" +
                           (f"；中位 {latency['median_seconds']}s / p95 {latency['p95_seconds']}s / 波动 {latency['range_seconds']}s"
                            if latency else "；无成功延迟") +
                           (f"；HTTP {_format_status_counts(model['http_status_counts'])}" if model['successes'] < model['attempts'] else ""))
        combined_latency = row["combined"]["successful_latency"]
        combined = (f"{row['combined']['successes']}/{row['combined']['attempts']} 成功" +
                    (f"；中位 {combined_latency['median_seconds']}s / p95 {combined_latency['p95_seconds']}s"
                     if combined_latency else "；无成功延迟"))
        models_rtt = row["models_probe"]["latency"]
        rtt = (f"状态 {_format_status_counts(row['models_probe']['status_counts'])}；中位 {models_rtt['median_seconds']}s / p95 {models_rtt['p95_seconds']}s"
               if models_rtt else f"状态 {_format_status_counts(row['models_probe']['status_counts'])}；无 RTT 样本")
        lines.append(f"| `{host}` | {metrics[0]} | {metrics[1]} | {combined} | {rtt} |")

    selection = results["selection"]
    if selection["selected_host"]:
        lines.extend(["", f"观测最佳入口：`{selection['selected_host']}/v1`。按有效 JSON 成功数优先，达到每种模型至少 {selection['minimum_successes_per_model']} / {results['design']['rounds']} 次有效成功后，再比较成功响应中位数、p95 与范围。只有 GPT 与 Claude 均达到 {selection['config_update_successes_per_model']} / {results['design']['rounds']} 次，才写入未来配置。"])
    else:
        lines.extend(["", f"本轮不改 API 配置：没有入口同时达到每种模型至少 {selection['minimum_successes_per_model']} / {results['design']['rounds']} 次有效成功。"])
    update = results.get("config_update", {"applied": False})
    if update.get("applied"):
        lines.append("已只更新 GPT 与 Claude cast 配置的 `base_url`；品牌、模型名及生成参数保持原值。旧入口见 JSON 的 `config_update.files[].previous_base_url`。")
    else:
        lines.append("配置未改；JSON 中记录了推荐入口和完整样本，可用 `--apply-best` 按同一门槛更新未来配置。")

    preflight = results["protocol"]["unauthenticated_preflight"]
    preflight_text = ", ".join(f"{item['host']} `{item['path']}`={item['status_code']}" for item in preflight)
    redirects = [item for item in preflight if item.get("redirect_location")]
    redirect_text = ("发现的重定向位置：" + ", ".join(
        f"{item['host']} `{item['path']}` → `{item['redirect_location']}`" for item in redirects)
        if redirects else "无重定向")
    usage = results["summary"].get("provider_reported_usage", {})
    token_line = (f"GPT {usage.get('gpt', {}).get('total_tokens', 0)} tokens；"
                  f"Claude Sonnet 5.5 {usage.get('claude_sonnet_5_5', {}).get('total_tokens', 0)} tokens")
    total_tokens = sum(item.get("total_tokens", 0) for item in usage.values())
    lines.extend(["", f"无认证预探：{preflight_text}。{redirect_text}。`/v1/models` 的 401 是预期鉴权响应，确认路由存在，不代表模型请求成功。", "",
                  f"Claude 实测请求模型为 `{results['design']['model_names']['claude_sonnet_5_5']}`；cast 配置仍保留原来的 `claude-haiku-5-5`，本次只改了 API 根路径。GPT-key 的 `/v1/models` 列表三域都包含 GPT、未列出 Sonnet；但 Anthropic `/messages` 小请求均返回请求的 Sonnet 模型名和 response ID，列表缺席不作为失败。",
                  f"服务端用量回执（非账单）：{token_line}；合计 {total_tokens} tokens。",
                  "范围：每模型每入口 3 次、统一短 prompt、64 输出 token 上限、18 秒 socket timeout、`attempts=1`。表中延迟只统计有效成功响应；失败尝试的总延迟、状态和错误类别在 JSON。结果不代表战时报文、大上下文延迟或 SLA；只有三次样本，p95 使用 nearest-rank，等于观测最大值。旧配置域 `4router.net` 不在本次授权认证测试的三域白名单内。失败请求保留 `http_status=no_response` 和 `transport_or_client_error`，不计作成功。",
                  "", "完整请求 ID、状态、延迟、用量及每轮结果见同目录 `results.json`。"])
    return "\n".join(lines) + "\n"


def run_benchmark(output_dir, rounds=DEFAULT_ROUNDS, interval=DEFAULT_INTERVAL_SECONDS,
                  duration=DEFAULT_DURATION_SECONDS, timeout=DEFAULT_TIMEOUT_SECONDS,
                  apply_best=False):
    configs, gpt_key = _load_model_configs()
    preflight = []
    for host in HOSTS:
        preflight.append(_probe_no_auth(host, "/", min(timeout, 10)))
        preflight.append(_probe_no_auth(host, "/v1/models", min(timeout, 10)))
    started_at = utc_now()
    started = time.monotonic()

    test_configs = {
        alias: {"source": spec["source"], "model": spec["model"]}
        for alias, spec in configs.items()
    }
    rounds_result = []
    all_models_probes = []
    all_api_calls = []
    original_urlopen = urllib.request.urlopen

    def safe_urlopen(request, timeout=None, *args, **kwargs):
        return _open_with(ApprovedRedirectHandler(), request, timeout)

    urllib.request.urlopen = safe_urlopen
    try:
        for round_index in range(rounds):
            scheduled_offset = round_index * interval
            wait = started + scheduled_offset - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            round_result = _probe_round(round_index + 1, scheduled_offset, test_configs,
                                        gpt_key, timeout)
            rounds_result.append(round_result)
            all_models_probes.extend(round_result["models_probes"])
            all_api_calls.extend(round_result["api_calls"])
    finally:
        urllib.request.urlopen = original_urlopen

    planned_end = started + duration
    wait = planned_end - time.monotonic()
    if wait > 0:
        time.sleep(wait)
    finished_at = utc_now()
    elapsed = round(time.monotonic() - started, 3)
    model_names = {alias: spec["model"] for alias, spec in configs.items()}
    results = {
        "run_id": "router_benchmark_20261112",
        "started_at_utc": started_at, "finished_at_utc": finished_at,
        "duration_seconds": elapsed,
        "protocol": {
            "api_roots": [base_url_for(host) for host in HOSTS],
            "request_paths": {"models": "/v1/models", "gpt": "/v1/chat/completions",
                              "claude_sonnet_5_5": "/v1/messages"},
            "unauthenticated_preflight": preflight,
            "authenticated_redirect_policy": "HTTPS redirects only to the three exact approved candidate hosts; other hosts and HTTPS downgrades are blocked before following.",
            "models_probe_auth": "GPT cast key read with model_client.api_key_from_environment; key and headers are never persisted.",
        },
        "design": {
            "rounds": rounds, "scheduled_offsets_seconds": [index * interval for index in range(rounds)],
            "interval_seconds": interval, "planned_duration_seconds": duration,
            "timeout_seconds": timeout, "attempts_per_real_request": 1,
            "model_names": model_names, "messages": MESSAGES,
            "max_output_tokens": SAMPLE_MAX_TOKENS, "reasoning_effort": "low",
            "response_acceptance": "valid JSON object with exactly {ok: true, text: 'ready'} and complete response",
            "metric_definition": "success_rate counts only complete accepted JSON replies; HTTP status is recorded separately; total latency is client-observed request duration.",
        },
        "rounds": rounds_result, "models_probes": all_models_probes,
        "api_calls": all_api_calls,
    }
    results["summary"] = summarize(results)
    results["summary"]["provider_reported_usage"] = {
        alias: _usage_summary([row for row in all_api_calls if row["model_alias"] == alias])
        for alias in MODEL_SPECS
    }
    required = math.ceil(2 * rounds / 3)
    best_host = choose_best_host(results["summary"], rounds)
    update_ready = bool(best_host) and all(
        results["summary"]["by_endpoint_model"][best_host]["models"][alias]["successes"] == rounds
        for alias in MODEL_SPECS
    )
    results["selection"] = {
        "selected_host": best_host,
        "minimum_successes_per_model": required,
        "config_update_successes_per_model": rounds,
        "ranking": "highest combined valid-response success count, then lowest successful-response median, p95, and latency range",
    }
    results["config_update"] = apply_best_host(best_host) if apply_best and update_ready else {
        "applied": False,
        "reason": ("--apply-best was not requested" if best_host else "No endpoint met the per-model success threshold")
                  if not apply_best or not best_host else "Selected endpoint did not return valid output in every round for both models",
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "results.json"
    report_path = output_dir / "report.md"
    json_path.write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report_path.write_text(_report(results), encoding="utf-8")
    return results


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "runs" / "router_benchmark_20261112")
    parser.add_argument("--rounds", type=int, default=DEFAULT_ROUNDS)
    parser.add_argument("--interval", type=int, default=DEFAULT_INTERVAL_SECONDS)
    parser.add_argument("--duration", type=int, default=DEFAULT_DURATION_SECONDS)
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_SECONDS)
    parser.add_argument("--apply-best", action="store_true", help="Update only the two cast config base_url values if both models meet the success threshold.")
    args = parser.parse_args(argv)
    if args.rounds < 1 or args.interval < 1 or args.duration < (args.rounds - 1) * args.interval or not 1 <= args.timeout <= 25:
        parser.error("Require rounds >= 1, interval >= 1, duration to cover all scheduled starts, and timeout between 1 and 25 seconds.")
    results = run_benchmark(args.output_dir, args.rounds, args.interval,
                            args.duration, args.timeout, args.apply_best)
    print(json.dumps({"run_id": results["run_id"], "duration_seconds": results["duration_seconds"],
                      "selected_host": results["selection"]["selected_host"],
                      "config_update": results["config_update"],
                      "results_file": str(args.output_dir / "results.json"),
                      "report_file": str(args.output_dir / "report.md")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
