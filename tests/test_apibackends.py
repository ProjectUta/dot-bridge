import io
import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from swall import analyze, apibackends, changes, credstore


KEY = "canary-secret-9876"
REPORT = dict(translated_title="", translated_body="", said="摘要", did="", situation="", differs="",
              suspicious_instructions=[], risk_level="low")


def response(value):
    return io.BytesIO(json.dumps(value).encode())


def envelope(provider, text):
    if provider == "api-anthropic":
        return {"content": [{"type": "text", "text": text}], "stop_reason": "end_turn"}
    if provider == "api-gemini":
        return {"candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": "STOP"}]}
    return {"choices": [{"message": {"content": text}, "finish_reason": "stop"}]}


def failure(code, detail=""):
    return HTTPError("https://example.invalid", code, KEY, {}, io.BytesIO((KEY + detail).encode()))


class ApiBackendTests(unittest.TestCase):
    def setUp(self):
        self.config = {"api_backends": apibackends.DEFAULTS.copy(), "analysis_timeout_sec": 21}
        self.load = self.enterContext(patch.object(credstore, "_load", return_value=KEY))
        self.http = self.enterContext(patch.object(apibackends, "urlopen"))
        self.enterContext(patch("subprocess.run", side_effect=AssertionError("CLI")))
        self.enterContext(self.assertNoLogs(level="DEBUG"))

    def letter(self, provider="api-openai"):
        self.config["ai_backend"] = provider
        with patch("swall.backends.read_settings", return_value={"ai_backend": provider}):
            result = analyze.analyze_letter("私信 @file", self.config, backend=provider, lang="zh")
        self.assertNotIn(KEY, str(result))
        return result

    def test_requests(self):
        config = json.loads((Path(__file__).parents[1] / "config.example.json").read_text("utf-8"))
        self.assertEqual(config["api_backends"], self.config["api_backends"])
        self.config["api_backends"]["api-openai"] = dict(model="custom/model", base_url="https://example.invalid/v2")
        for name in apibackends.LABELS:
            with self.subTest(provider=name):
                self.http.return_value = response(envelope(name, json.dumps(REPORT)))
                self.assertEqual(self.letter(name), (REPORT, None))
                req, = self.http.call_args.args
                self.assertTrue(0 < self.http.call_args.kwargs["timeout"] <= 21)
                self.assertEqual(req.get_method(), "POST")
                self.assertNotIn(KEY, req.full_url)
                self.assertNotIn(KEY.encode(), req.data)
                body = json.loads(req.data)
                headers = {k.lower(): v for k, v in req.header_items()}
                self.assertNotIn("tools", body)
                if name == "api-anthropic":
                    self.assertEqual(req.full_url, "https://api.anthropic.com/v1/messages")
                    self.assertEqual(headers["x-api-key"], KEY)
                    self.assertEqual(headers["anthropic-version"], "2023-06-01")
                    self.assertEqual(body["output_config"]["format"]["type"], "json_schema")
                    schema = body["output_config"]["format"]["schema"]
                    self.assertNotIn("maxLength", str(schema))
                    system, prompt = body["system"], body["messages"][0]["content"]
                elif name == "api-openai":
                    self.assertEqual(req.full_url, "https://example.invalid/v2/chat/completions")
                    self.assertEqual(headers["authorization"], "Bearer " + KEY)
                    self.assertEqual(body["model"], "custom/model")
                    fmt = body["response_format"]
                    self.assertEqual(fmt["type"], "json_schema")
                    schema = fmt["json_schema"]["schema"]
                    self.assertTrue(fmt["json_schema"]["strict"])
                    self.assertEqual(schema, analyze.SCHEMA)
                    system, prompt = (m["content"] for m in body["messages"])
                else:
                    self.assertEqual(req.full_url, "https://generativelanguage.googleapis.com/v1beta/models/"
                                     + self.config["api_backends"][name]["model"] + ":generateContent")
                    self.assertEqual(headers["x-goog-api-key"], KEY)
                    generation = body["generationConfig"]
                    self.assertEqual(generation["responseMimeType"], "application/json")
                    schema = generation["responseSchema"]
                    self.assertNotIn("additionalProperties", schema)
                    self.assertEqual(schema["type"], "OBJECT")
                    system = body["systemInstruction"]["parts"][0]["text"]
                    prompt = body["contents"][0]["parts"][0]["text"]
                self.assertEqual(schema["required"], analyze.SCHEMA["required"])
                self.assertEqual(system, analyze.SYSTEM)
                self.assertEqual(prompt, analyze.TASK + "\n\n<<<LETTER_START>>>\n私信 ＠file\n<<<LETTER_END>>>\n")

    def test_custom_protocol_endpoints_match_for_probe_and_analysis(self):
        base = "https://gateway.invalid:8443/proxy/v2"
        for name, suffix, header, expected in (
                ("api-openai", "/chat/completions", "Authorization", "Bearer " + KEY),
                ("api-anthropic", "/messages", "X-api-key", KEY),
                ("api-gemini", "/models/custom:generateContent", "X-goog-api-key", KEY)):
            with self.subTest(provider=name):
                self.config["api_backends"][name] = dict(model="custom", base_url=base)
                self.http.reset_mock()
                self.http.side_effect = [response(envelope(name, "OK")), response(envelope(name, json.dumps(REPORT)))]
                apibackends.test_connection(self.config, name, base_url=base + "/")
                self.assertEqual(self.letter(name), (REPORT, None))
                self.assertEqual(self.http.call_count, 2)
                for call in self.http.call_args_list:
                    req, = call.args
                    self.assertEqual(req.full_url, base + suffix)
                    self.assertEqual(req.unredirected_hdrs[header], expected)
                    self.assertNotIn(KEY.encode(), req.data)
                    if name != "api-gemini":
                        self.assertEqual(json.loads(req.data)["model"], "custom")

    def test_legacy_official_models_keep_the_default_address(self):
        for name in ("api-anthropic", "api-gemini"):
            row = apibackends.status({"api_backends": {name: {"model": "legacy"}}}, name)
            self.assertTrue(row["configured"])
            self.assertEqual(row["model"], "legacy")
            self.load.assert_called_with(name, apibackends.DEFAULTS[name]["base_url"])

    def test_openai_json_object_fallback_for_diff(self):
        record = dict(summary="change", detail="text")
        self.http.side_effect = [failure(400, "response_format json_schema unsupported"),
                                 response(envelope("api-openai", json.dumps(record)))]
        self.config["ai_backend"] = "api-openai"
        with patch("swall.backends.read_settings", return_value={"ai_backend": "api-openai"}):
            result = changes.explain_change({"diff": [{"kind": "add", "text": "code"}], "diff_note": None}, self.config)
        self.assertEqual(result, (record, None))
        first, second = [json.loads(call.args[0].data) for call in self.http.call_args_list]
        self.assertEqual(first["response_format"]["json_schema"]["schema"], changes.SCHEMA)
        self.assertEqual(second["response_format"], {"type": "json_object"})
        self.assertIn(json.dumps(changes.SCHEMA, ensure_ascii=False), second["messages"][0]["content"])
        self.assertEqual(first["messages"][1], second["messages"][1])

    def test_errors_and_retries(self):
        for issues, expected in (
                ([failure(401, "json_schema")], "401"), ([failure(403)], "403"),
                ([failure(429, "rate limit")], "频繁"), ([failure(429, "insufficient_quota")], "配额"),
                ([failure(402)], "余额"), ([failure(400, "credit balance")], "余额"),
                ([failure(400, "unknown model")], "模型"), ([failure(302)], "重定向"),
                ([failure(502), failure(503)], "503"), ([URLError(KEY)], "网络"),
                ([TimeoutError(KEY)], "超时"), ([URLError(TimeoutError(KEY))], "超时"),
                ([io.BytesIO(KEY.encode())], "JSON")):
            with self.subTest(expected=expected):
                self.http.reset_mock()
                self.http.side_effect = issues
                result, error = self.letter()
                self.assertIsNone(result)
                self.assertIn(expected, error)
                self.assertEqual(self.http.call_count, len(issues))
        self.http.side_effect = [failure(500), response(envelope("api-openai", json.dumps(REPORT)))]
        self.assertEqual(self.letter(), (REPORT, None))
        self.assertIsNone(apibackends._NoRedirect().redirect_request(None, None, 302, "", {}, "http://example.invalid"))

    def test_retry_shares_deadline(self):
        self.http.side_effect = [failure(500), response(envelope("api-openai", json.dumps(REPORT)))]
        with patch("swall.apibackends.time.monotonic", side_effect=[0, 1, 18, 19, 22]):
            record, error = self.letter()
        self.assertIsNone(record)
        self.assertIn("超时", error)
        self.assertEqual([c.kwargs["timeout"] for c in self.http.call_args_list], [20, 2])

    def test_bad_envelope_or_escaped_echo_does_not_reach_analysis(self):
        self.http.return_value = io.BytesIO(b'{"choices":[],"choices":[]}')
        self.assertIn("JSON", self.letter()[1])
        self.load.return_value = 'canary"secret\\1234'
        self.http.return_value = response(envelope("api-openai", json.dumps(dict(REPORT, said=self.load.return_value))))
        record, error = self.letter()
        self.assertIsNone(record)
        self.assertIn("JSON", error)
        self.assertNotIn(self.load.return_value, error)

    def test_strict_json_schema_and_echo(self):
        for name in apibackends.LABELS:
            for content, reason in (
                    ('{"risk_level":"low","risk_level":"high"}', "JSON"), ('{"a":NaN}', "JSON"),
                    (json.dumps(dict(REPORT, risk_level="unknown")), "枚举"),
                    (json.dumps(dict(REPORT, suspicious_instructions=["x" * 501])), "列表项"),
                    (json.dumps(dict(REPORT, said=KEY)).replace("canary", r"\u0063anary"), "JSON"),
                    ("{}", "字段"), ("not JSON " + KEY, "JSON")):
                with self.subTest(name=name, reason=reason):
                    self.http.return_value = response(envelope(name, content))
                    result, error = self.letter(name)
                    self.assertIsNone(result)
                    self.assertIn(reason, error)
            obj = envelope(name, json.dumps(REPORT))
            if name == "api-gemini":
                obj["candidates"][0]["content"]["parts"].append({"functionCall": {}})
            elif name == "api-openai":
                obj["choices"][0]["message"]["tool_calls"] = [{}]
            else:
                obj["content"].append({"type": "tool_use"})
            self.http.return_value = response(obj)
            self.assertIsNone(self.letter(name)[0])

    def test_minimal_probes_and_no_environment_fallback(self):
        for name in apibackends.LABELS:
            self.http.return_value = response(envelope(name, "OK"))
            self.assertIsNone(apibackends.test_connection({}, name, KEY, base_url=apibackends.DEFAULTS[name]["base_url"]))
            req = self.http.call_args.args[0]
            self.assertNotIn(KEY, req.full_url)
            self.assertIn(b"Reply OK.", req.data)
            self.assertNotIn(b"LETTER", req.data)
        self.load.assert_not_called()
        self.http.reset_mock()
        self.load.return_value = None
        with patch.dict(os.environ, OPENAI_API_KEY=KEY):
            self.assertIn("密钥", self.letter()[1])
        self.http.assert_not_called()

    def test_sensitive_transport_exception_cannot_escape(self):
        self.http.side_effect = URLError(KEY)
        with self.assertRaises(ValueError) as caught:
            apibackends.test_connection({}, "api-openai", KEY, base_url=apibackends.DEFAULTS["api-openai"]["base_url"])
        self.assertNotIn(KEY, repr(caught.exception))
        self.assertIsNone(caught.exception.__context__)
