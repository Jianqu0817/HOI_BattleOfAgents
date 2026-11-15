"""Offline security, selection, and bounded-call tests for router_benchmark."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import router_benchmark as benchmark


class RouterBenchmarkTests(unittest.TestCase):
    def test_authenticated_api_root_is_limited_to_the_approved_hosts(self):
        self.assertEqual(benchmark.base_url_for("4router.ai"), "https://4router.ai/v1")
        with self.assertRaises(ValueError):
            benchmark.base_url_for("example.com")

    def test_authenticated_redirects_stay_on_https_and_the_allowlist(self):
        handler = benchmark.ApprovedRedirectHandler()
        request = urllib.request.Request(
            "https://4router.ai/v1/chat/completions", data=b"{}",
            headers={"Authorization": "Bearer test-secret"},
        )
        accepted = handler.redirect_request(
            request, None, 302, "Found", {}, "https://api.4router.net/v1/chat/completions"
        )
        self.assertEqual(urlsplit(accepted.full_url).hostname, "api.4router.net")
        for target in ("http://api.4router.net/v1/chat/completions",
                       "https://outside.example/v1/chat/completions",
                       "https://api.4router.net:8443/v1/chat/completions",
                       "https://user:password@hk.4router.net/v1/chat/completions"):
            with self.subTest(target=target), self.assertRaises(urllib.error.URLError):
                handler.redirect_request(request, None, 302, "Found", {}, target)

    def test_p95_is_nearest_rank_and_reports_observed_spread(self):
        result = benchmark.latency_summary([1.0, 3.0, 2.0])
        self.assertEqual(result["median_seconds"], 2.0)
        self.assertEqual(result["p95_seconds"], 3.0)
        self.assertEqual(result["range_seconds"], 2.0)
        self.assertEqual(result["p95_method"], "nearest_rank")

    def test_provider_usage_totals_ignore_failed_calls_without_usage(self):
        result = benchmark._usage_summary([
            {"usage": {"prompt_tokens": 10, "completion_tokens": 4, "total_tokens": 14}},
            {"usage": None},
            {"usage": {"prompt_tokens": 6, "completion_tokens": 3, "total_tokens": 9}},
        ])
        self.assertEqual(result, {"samples_with_usage": 2, "prompt_tokens": 16,
                                  "completion_tokens": 7, "total_tokens": 23})

    def test_live_model_request_is_one_attempt_and_requires_the_exact_small_json(self):
        source = {
            "base_url": "https://4router.net/v1", "model": "gpt-6.1-terra",
            "api_key_env": "IRON_GPT_API_KEY", "temperature": 0.3,
            "max_tokens": 4096, "timeout_seconds": 90,
            "request_parameters": {"reasoning_effort": "low", "max_tokens": 4096},
            "json_mode": True,
        }
        metadata = {"requested_model": "gpt-6.1-terra", "returned_model": "gpt-6.1-terra",
                    "response_id": "resp-test", "elapsed_seconds": 0.01,
                    "finish_reason": "stop", "usage": {"total_tokens": 15}}
        with patch("model_client.complete", return_value=({"ok": True, "text": "ready"}, metadata)) as complete:
            result = benchmark._model_probe("4router.ai", "gpt",
                                            {"source": source, "model": "gpt-6.1-terra"}, 18)
        complete.assert_called_once()
        self.assertEqual(complete.call_args.kwargs["attempts"], 1)
        self.assertTrue(result["success"])
        self.assertEqual(result["response_id"], "resp-test")
        with patch("model_client.complete", return_value=({"ok": True, "text": "not-ready"}, metadata)):
            invalid = benchmark._model_probe("4router.ai", "gpt",
                                             {"source": source, "model": "gpt-6.1-terra"}, 18)
        self.assertFalse(invalid["success"])
        self.assertEqual(invalid["error_kind"], "unexpected_json_shape")

    def test_selection_prefers_success_rate_before_latency(self):
        api_calls = []
        for host in benchmark.HOSTS:
            for alias in benchmark.MODEL_SPECS:
                for index in range(3):
                    selected = host == "api.4router.net"
                    success = selected or (host == "4router.ai" and index < 2)
                    api_calls.append({
                        "host": host, "model_alias": alias,
                        "requested_model": "sample-model", "success": success,
                        "http_status": 200 if success else 503,
                        "total_latency_seconds": 8.0 if selected else 0.1,
                    })
        results = {"api_calls": api_calls, "models_probes": []}
        summary = benchmark.summarize(results)
        self.assertEqual(benchmark.choose_best_host(summary, 3), "api.4router.net")


if __name__ == "__main__":
    unittest.main()
