"""无工具的 HTTPS 分析。服务端响应和传输异常均不作为诊断文本。"""
import json
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from . import credstore


LABELS = {"api-anthropic": "Anthropic API", "api-openai": "OpenAI 兼容 API", "api-gemini": "Gemini API"}
DEFAULTS = {
    "api-anthropic": {"model": "claude-haiku-5-5", "base_url": "https://api.anthropic.com/v1"},
    "api-openai": {"model": "gpt-5.4-mini", "base_url": "https://api.openai.com/v1"},
    "api-gemini": {"model": "gemini-3.6-flash", "base_url": "https://generativelanguage.googleapis.com/v1beta"},
}
_LIMIT = 4 * 1024 * 1024


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def urlopen(request, *, timeout):
    # Keep urllib's default TLS verification and proxy handling, without
    # installing a process-wide opener or forwarding requests to redirects.
    return build_opener(_NoRedirect).open(request, timeout=timeout)


def _check_secret(key, settings):
    if key and any(key in field for field in settings.values()):
        raise ValueError("模型或 API 地址中不能包含密钥")


def settings(provider, model=None, base_url=None):
    if not isinstance(provider, str) or provider not in DEFAULTS:
        raise ValueError("无效的 API 服务商")
    defaults = DEFAULTS[provider]
    if model is None:
        model = defaults["model"]
    if base_url is None:
        base_url = defaults["base_url"]
    if not isinstance(model, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:/+-]{0,199}", model):
        raise ValueError("API 模型名无效")
    if provider == "api-gemini" and ("/" in model or ":" in model):
        raise ValueError("请填写 Gemini 模型名，无需 models/ 前缀")
    if not isinstance(base_url, str) or len(base_url) > 2048:
        raise ValueError("无效的 HTTPS 地址或端口")
    try:
        url = urlsplit(base_url)
        valid = (url.hostname and url.port != 0
                 and re.fullmatch(r"(?:[a-zA-Z0-9.-]+|\[[a-fA-F0-9:.]+\])(?::[0-9]+)?", url.netloc)) and not url.netloc.endswith(":")
    except ValueError:
        raise ValueError("无效的 HTTPS 地址或端口") from None
    # The protocol supplies the final path. Never silently retarget a saved credential.
    path = url.path.rstrip("/").lower()
    if ((provider == "api-openai" and path.endswith("/chat/completions"))
            or (provider == "api-anthropic" and path.endswith("/messages"))
            or (provider == "api-gemini" and re.search(r"/models(?:/[^/]+:generatecontent)?$", path))):
        raise ValueError("请填写 API 基础地址（Base URL），不含请求端点")
    if not re.fullmatch(r"https://[a-zA-Z0-9.\[\]:-]+(?:/[a-zA-Z0-9._~/-]*)?", base_url):
        raise ValueError("API 地址必须使用 HTTPS，不能含账号、查询串或片段")
    if not valid or set(url.path.split("/")) & {".", ".."}:
        raise ValueError("无效的 HTTPS 地址或端口")
    return dict(model=model, base_url=base_url.rstrip("/"))


def proposed(config, provider, key, model, base_url):
    credstore.validate(key)
    if not base_url:
        raise ValueError("请填写 API 地址")
    if not isinstance(provider, str) or provider not in DEFAULTS:
        raise ValueError("无效的 API 服务商")
    entries = config.get("api_backends", {})
    current = entries.get(provider, {}) if isinstance(entries, dict) else {}
    if not isinstance(current, dict):
        current = {}
    fields = settings(provider, current.get("model") if model is None else model,
                      base_url)
    _check_secret(key, fields)
    return fields


def _configured(config, provider):
    entries = config.get("api_backends")
    entry = entries.get(provider) if isinstance(entries, dict) else None
    if (not isinstance(entry, dict) or not entry.get("model")
            or provider == "api-openai" and not entry.get("base_url")):
        raise ValueError("请先配置 API 模型和地址")
    return settings(provider, entry["model"], entry.get("base_url"))


def _saved_key(provider, fields):
    key = credstore._load(provider, fields["base_url"])
    if not key:
        raise ValueError("请先保存 API 密钥")
    _check_secret(key, fields)
    return key


def status(config, provider):
    row = dict(id=provider, label=LABELS[provider], configured=False, masked_tail=None, **DEFAULTS[provider])
    try:
        fields = _configured(config, provider)
        key = credstore._load(provider, fields["base_url"])
        _check_secret(key, fields)
        row.update(fields)
        if not key:
            raise ValueError("请先保存 API 密钥")
        # Compatibility marker for the wizard's saved/delete controls. No key bytes.
        row.update(configured=True, masked_tail="••••")
    except ValueError as error:
        row["error"] = str(error)
    return row


def _wire_schema(schema, provider):
    # The APIs support different JSON Schema subsets. Keep every property,
    # required field and enum. The original schema is always enforced locally.
    omitted = {"maxLength", "maxItems"} if provider == "api-anthropic" else set()
    if provider == "api-gemini":
        omitted = {"additionalProperties", "maxLength"}
    result = {k: v for k, v in schema.items() if k not in omitted}
    if "properties" in schema:
        result["properties"] = {k: _wire_schema(v, provider) for k, v in schema["properties"].items()}
    if "items" in schema:
        result["items"] = _wire_schema(schema["items"], provider)
    if provider == "api-gemini":
        result["type"] = schema["type"].upper()
    return result


def _request(provider, fields, key, system, prompt, schema, fallback):
    base, model = fields["base_url"], fields["model"]
    probe = schema is None
    if provider == "api-anthropic":
        url = base + "/messages"
        headers = {"x-api-key": key, "anthropic-version": "2023-06-01"}
        body = dict(model=model, max_tokens=16 if probe else 32768,
                    messages=[dict(role="user", content=prompt)])
        if not probe:
            body.update(system=system, output_config={"format": {
                "type": "json_schema", "schema": _wire_schema(schema, provider)}})
    elif provider == "api-openai":
        url = base + "/chat/completions"
        headers = {"Authorization": "Bearer " + key}
        body = dict(model=model, messages=[dict(role="user", content=prompt)])
        if probe:
            limit = "max_completion_tokens" if base == DEFAULTS[provider]["base_url"] else "max_tokens"
            body[limit] = 16
        else:
            if fallback:
                system += "\n\nJSON Schema:\n" + json.dumps(schema, ensure_ascii=False)
                body["response_format"] = {"type": "json_object"}
            else:
                body["response_format"] = {"type": "json_schema", "json_schema": {
                    "name": "analysis", "strict": True, "schema": schema}}
            body["messages"].insert(0, dict(role="system", content=system))
    else:
        url = f"{base}/models/{model}:generateContent"
        headers = {"x-goog-api-key": key}
        body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}]}
        if probe:
            body["generationConfig"] = {"maxOutputTokens": 16}
        else:
            body["systemInstruction"] = {"parts": [{"text": system}]}
            body["generationConfig"] = {"responseMimeType": "application/json",
                                        "responseSchema": _wire_schema(schema, provider)}
    data = json.dumps(body, ensure_ascii=False).encode()
    if key in url or key.encode() in data:
        raise ValueError("请求内容中不能包含 API 密钥")
    request = Request(url, data=data, headers={"Content-Type": "application/json"})
    for name, value in headers.items():
        request.add_unredirected_header(name, value)
    return request


def _response(provider, envelope, probe):
    if not isinstance(envelope, dict) or envelope.get("error"):
        raise ValueError
    if provider == "api-anthropic":
        if envelope.get("stop_reason") not in (None, "end_turn", "stop_sequence") and not probe:
            raise ValueError
        parts = envelope["content"]
        if any(part["type"] != "text" for part in parts):
            raise ValueError
    elif provider == "api-openai":
        choice, = envelope["choices"]
        msg = choice["message"]
        if (msg.get("tool_calls") or msg.get("function_call") or msg.get("refusal")
                or not probe and choice.get("finish_reason") not in (None, "stop")):
            raise ValueError
        return msg["content"]
    else:
        candidate, = envelope["candidates"]
        if not probe and candidate.get("finishReason") not in (None, "STOP"):
            raise ValueError
        parts = candidate["content"]["parts"]
        if any(set(part) - {"text", "thoughtSignature"} for part in parts):
            raise ValueError
    return "".join(p["text"] for p in parts)


def _quota(detail):
    return any(word in detail for word in (
        "insufficient_quota", "insufficient_balance", "insufficient balance", "credit balance",
        "insufficient credits", "billing", "quota exceeded", "quota_exceeded", "exceeded your current quota",
        "余额不足", "配额不足"))  # i18n: wire


def _failure(code, detail):
    if code in (401, 403):
        return f"API 认证失败或没有权限（{code}），请检查密钥和模型权限"
    if code == 402 or _quota(detail):
        return "API 余额或配额不足，请检查用量和账单"
    if code == 429:
        return "API 请求过于频繁（429），请稍后重试"
    if 500 <= code < 600:
        return f"API 服务暂时不可用（{code}），请稍后重试"
    if 300 <= code < 400:
        return "API 地址发生重定向，请检查 HTTPS 地址"
    return f"API 请求失败（{code}），请检查模型名、地址和接口兼容性"


def _post(request, timeout):
    try:
        with urlopen(request, timeout=timeout) as response:
            return response.read(_LIMIT + 1), None, ""
    except HTTPError as error:
        code = error.code
        detail = ""
        try:
            with error:
                detail = error.read(65536).decode("utf-8", "ignore").lower()
        except Exception:
            pass
        return None, code, detail
    except Exception as error:
        reason = error.reason if isinstance(error, URLError) else error
        message = "API 请求超时" if isinstance(reason, TimeoutError) else "API 网络连接失败，请检查网络、代理和证书"
    raise ValueError(message)


def _echoed(key, value):
    if isinstance(value, str):
        return key in value
    if isinstance(value, list):
        return any(_echoed(key, item) for item in value)
    if isinstance(value, dict):
        return any(key in name or _echoed(key, item) for name, item in value.items())
    return False


def _call(provider, fields, key, timeout, system="", prompt="Reply OK.", schema=None):
    from .backends import _json

    deadline = time.monotonic() + timeout
    retried = fallback = False
    while True:
        request = _request(provider, fields, key, system, prompt, schema, fallback)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ValueError("API 请求超时")
        raw, code, detail = _post(request, remaining)
        if time.monotonic() > deadline:
            raise ValueError("API 请求超时")
        if raw is not None:
            break
        if 500 <= code < 600 and not retried:
            retried = True
            continue
        if (provider == "api-openai" and schema and not fallback and code in (400, 422)
                and not _quota(detail)
                and any(term in detail for term in ("json_schema", "response_format", "json schema"))):
            fallback = True
            continue
        raise ValueError(_failure(code, detail))

    try:
        if len(raw) > _LIMIT:
            raise ValueError
        content = _response(provider, _json(raw), schema is None)
        if schema is None:
            return None
        record = _json(content.encode("utf-8"))
        # Reject echoed credentials even when escaped in either JSON layer.
        if not _echoed(key, record):
            return record
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        pass
    raise ValueError("API 返回的 JSON 无效、含工具调用或内容不完整")


def analyze(config, provider, task, system, schema, payload):
    fields = _configured(config, provider)
    key = _saved_key(provider, fields)
    prompt = task + "\n\n" + payload.decode("utf-8")
    return _call(provider, fields, key, config["analysis_timeout_sec"], system, prompt, schema)


def test_connection(config, provider, key=None, model=None, base_url=None):
    if not isinstance(provider, str) or provider not in DEFAULTS:
        raise ValueError("无效的 API 服务商")
    if not base_url:
        raise ValueError("请填写 API 地址")
    if key is None:
        current = _configured(config, provider)
        fields = settings(provider, current["model"] if model is None else model,
                          base_url)
        if fields["base_url"] != current["base_url"]:
            raise ValueError("测试新地址时请重新填写密钥")
        key = _saved_key(provider, fields)
    else:
        fields = proposed(config, provider, key, model, base_url)
    _call(provider, fields, key, config.get("analysis_timeout_sec", 180))
