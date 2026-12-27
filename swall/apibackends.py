"""无工具的 HTTPS 分析。服务端响应和传输异常均不作为诊断文本。"""
import json
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from . import credstore
from .api_providers import BY_ID, CATALOG, DEFAULTS, LABELS, is_entry_id


_LIMIT = 4 * 1024 * 1024


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def urlopen(request, *, timeout):
    # Keep urllib's default TLS verification and proxy handling, without
    # installing a process-wide opener or forwarding requests to redirects.
    return build_opener(_NoRedirect).open(request, timeout=timeout)


def migrate(config):
    """Upgrade only old rows in memory. The next ordinary write persists them."""
    rows = config.get("api_backends") if isinstance(config, dict) else None
    if not isinstance(rows, dict):
        return
    updated = None
    for name, defaults in DEFAULTS.items():
        old = rows.get(name)
        if not isinstance(old, dict) or "format" in old:
            continue
        if updated is None:
            updated = rows.copy()
        values = {**defaults, **old}
        if values == defaults:
            try:
                if not credstore._load(name, values["base_url"], migrate=False):
                    del updated[name]
                    continue
            except ValueError:
                # A locked or mismatched credential is still an entry to repair.
                pass
        protocol = name.removeprefix("api-")
        if values != defaults:
            # Incomplete custom rows were never usable. Don't guess an endpoint.
            if protocol == "openai" and "base_url" not in old:
                values["base_url"] = ""
            if "model" not in old:
                values["model"] = ""
        updated[name] = dict(values, format=protocol, provider=protocol,
                             label=LABELS[name], models=[values["model"]])
    if updated is not None:
        config["api_backends"] = updated


def entries(config):
    migrate(config)
    rows = config.get("api_backends")
    if not isinstance(rows, dict):
        return {}
    return {name: row for name, row in rows.items() if is_entry_id(name) and isinstance(row, dict)}


def _check_secret(key, fields):
    if key and any(key in text for text in (fields["label"], fields["base_url"], *fields["models"])):
        raise ValueError("模型或 API 地址中不能包含密钥")


def _validate_model(protocol, model):
    if not isinstance(model, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:/+-]{0,199}", model):
        raise ValueError("API 模型名无效")
    if protocol == "gemini" and ("/" in model or ":" in model):
        raise ValueError("请填写 Gemini 模型名，无需 models/ 前缀")


def _base_url(protocol, base_url):
    if not base_url:
        raise ValueError("请填写 API 地址")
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
    if ((protocol == "openai" and path.endswith("/chat/completions"))
            or (protocol == "anthropic" and path.endswith("/messages"))
            or (protocol == "gemini" and re.search(r"/models(?:/[^/]+:generatecontent)?$", path))):
        raise ValueError("请填写 API 基础地址（Base URL），不含请求端点")
    if not re.fullmatch(r"https://[a-zA-Z0-9.\[\]:-]+(?:/[a-zA-Z0-9._~/-]*)?", base_url):
        raise ValueError("API 地址必须使用 HTTPS，不能含账号、查询串或片段")
    if not valid or set(url.path.split("/")) & {".", ".."}:
        raise ValueError("无效的 HTTPS 地址或端口")
    return base_url.rstrip("/")


def _fields(entry, *, discovery=False):
    if not isinstance(entry, dict):
        raise ValueError("无效的 API 服务商")
    provider = entry.get("provider")
    preset = BY_ID.get(provider) if isinstance(provider, str) else None
    if provider != "custom" and not preset:
        raise ValueError("无效的 API 服务商")
    protocol = entry.get("format", preset and preset["format"])
    if protocol not in ("openai", "anthropic", "gemini") or preset and protocol != preset["format"]:
        raise ValueError("无效的 API 服务商")
    base = _base_url(protocol, entry.get("base_url"))
    label = entry.get("label", "")
    if not isinstance(label, str) or len(label) > 100 or not label.isprintable():
        raise ValueError("API 显示名称无效")
    label = label.strip() or (preset["label"] if preset else urlsplit(base).hostname)
    model = entry.get("model")
    models = entry.get("models")
    if discovery:
        # Fetching choices precedes selecting the first model.
        model, models = "", []
    else:
        if not isinstance(models, list) or not models or model not in models:
            raise ValueError("API 模型名无效")
        for item in models:
            _validate_model(protocol, item)
    return dict(provider=provider, format=protocol, label=label, base_url=base,
                model=model, models=list(dict.fromkeys(models)))


def _configured(config, name):
    migrate(config)
    rows = config.get("api_backends")
    row = rows.get(name) if isinstance(rows, dict) and is_entry_id(name) else None
    if not row:
        raise ValueError("请先配置 API 模型和地址")
    return _fields(row)


def _saved_key(name, fields):
    key = credstore._load(name, fields["base_url"])
    if not key:
        raise ValueError("请先保存 API 密钥")
    _check_secret(key, fields)
    return key


def _prepare(config, entry, key, *, discovery=False):
    fields = _fields(entry, discovery=discovery)
    name = entry.get("id")
    if name not in (None, "") and (not is_entry_id(name) or name not in entries(config)):
        raise ValueError("无效的 API 服务商")
    if key in (None, ""):
        if not name:
            raise ValueError("请先保存 API 密钥")
        current = _configured(config, name)
        if fields["base_url"] != current["base_url"]:
            raise ValueError("API 地址已更改，请重新保存密钥")
        key = _saved_key(name, fields)
    else:
        credstore.validate(key)
        _check_secret(key, fields)
    return fields, key


def proposed(config, entry, key=None):
    fields, _ = _prepare(config, entry, key)
    return fields


def status(config, name):
    row = dict(id=name, label=LABELS.get(name, name), configured=False, masked_tail=None,
               provider="custom", format="openai", models=[], model="", base_url="")
    try:
        fields = _configured(config, name)
        try:
            key = credstore._load(name, fields["base_url"])
        except ValueError:
            row.update(fields)
            raise
        _check_secret(key, fields)
        row.update(fields)
        if not key:
            raise ValueError("请先保存 API 密钥")
        # Compatibility marker for the wizard's saved/delete controls. No key bytes.
        row.update(configured=True, masked_tail="••••")
    except ValueError as error:
        row["error"] = str(error)
    return row


def _wire_schema(schema, protocol):
    # The APIs support different JSON Schema subsets. Keep every property,
    # required field and enum. The original schema is always enforced locally.
    omitted = {"maxLength", "maxItems"} if protocol == "anthropic" else set()
    if protocol == "gemini":
        omitted = {"additionalProperties", "maxLength"}
    result = {k: v for k, v in schema.items() if k not in omitted}
    if "properties" in schema:
        result["properties"] = {k: _wire_schema(v, protocol) for k, v in schema["properties"].items()}
    if "items" in schema:
        result["items"] = _wire_schema(schema["items"], protocol)
    if protocol == "gemini":
        result["type"] = schema["type"].upper()
    return result


def _authenticated(protocol, url, key, data=None):
    if key in url or (data and key.encode() in data):
        raise ValueError("请求内容中不能包含 API 密钥")
    request = Request(url, data=data, headers={"Content-Type": "application/json"} if data else {})
    if protocol == "anthropic":
        request.add_unredirected_header("x-api-key", key)
        request.add_unredirected_header("anthropic-version", "2023-06-01")
    elif protocol == "openai":
        request.add_unredirected_header("Authorization", "Bearer " + key)
    else:
        request.add_unredirected_header("x-goog-api-key", key)
    return request


def _request(protocol, fields, key, system, prompt, schema, fallback):
    base, model = fields["base_url"], fields["model"]
    probe = schema is None
    if protocol == "anthropic":
        url = base + "/messages"
        body = dict(model=model, max_tokens=16 if probe else 32768,
                    messages=[dict(role="user", content=prompt)])
        if not probe:
            body.update(system=system, output_config={"format": {
                "type": "json_schema", "schema": _wire_schema(schema, protocol)}})
    elif protocol == "openai":
        url = base + "/chat/completions"
        body = dict(model=model, messages=[dict(role="user", content=prompt)])
        if probe:
            limit = "max_completion_tokens" if base == BY_ID[protocol]["base_url"] else "max_tokens"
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
        body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}]}
        if probe:
            body["generationConfig"] = {"maxOutputTokens": 16}
        else:
            body["systemInstruction"] = {"parts": [{"text": system}]}
            body["generationConfig"] = {"responseMimeType": "application/json",
                                        "responseSchema": _wire_schema(schema, protocol)}
    data = json.dumps(body, ensure_ascii=False).encode()
    return _authenticated(protocol, url, key, data)


def _response(protocol, envelope, probe):
    if not isinstance(envelope, dict) or envelope.get("error"):
        raise ValueError
    if protocol == "anthropic":
        if envelope.get("stop_reason") not in (None, "end_turn", "stop_sequence") and not probe:
            raise ValueError
        parts = envelope["content"]
        if any(part["type"] != "text" for part in parts):
            raise ValueError
    elif protocol == "openai":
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


def _send(request, timeout):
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


def _call(protocol, fields, key, timeout, system="", prompt="Reply OK.", schema=None, *, discovery=False):
    from .backends import _json

    deadline = time.monotonic() + timeout
    retried = fallback = False
    while True:
        if discovery:
            request = _authenticated(protocol, fields["base_url"] + "/models", key)
        else:
            request = _request(protocol, fields, key, system, prompt, schema, fallback)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ValueError("API 请求超时")
        raw, code, detail = _send(request, remaining)
        if time.monotonic() > deadline:
            raise ValueError("API 请求超时")
        if raw is not None:
            break
        if 500 <= code < 600 and not retried:
            retried = True
            continue
        if (protocol == "openai" and schema and not fallback and code in (400, 422)
                and not _quota(detail)
                and any(term in detail for term in ("json_schema", "response_format", "json schema"))):
            fallback = True
            continue
        raise ValueError(_failure(code, detail))

    try:
        if len(raw) > _LIMIT:
            raise ValueError
        envelope = _json(raw)
        if discovery:
            return _models(protocol, envelope, key)
        content = _response(protocol, envelope, schema is None)
        if schema is None:
            return None
        record = _json(content.encode("utf-8"))
        # Reject echoed credentials even when escaped in either JSON layer.
        if not _echoed(key, record):
            return record
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        pass
    if discovery:
        raise ValueError("获取可用模型失败，请手动添加模型")
    raise ValueError("API 返回的 JSON 无效、含工具调用或内容不完整")


def _models(protocol, envelope, key):
    if not isinstance(envelope, dict) or envelope.get("error"):
        raise ValueError
    gemini = protocol == "gemini"
    rows = envelope["models" if gemini else "data"]
    if not isinstance(rows, list):
        raise ValueError
    names = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        name = row.get("name" if gemini else "id")
        if not isinstance(name, str) or key in name:
            continue
        if gemini:
            methods = row.get("supportedGenerationMethods", ["generateContent"])
            if not isinstance(methods, list) or "generateContent" not in methods:
                continue
            name = name.removeprefix("models/")
        try:
            _validate_model(protocol, name)
        except ValueError:
            continue
        names[name] = None
    if not names:
        raise ValueError
    return list(names)


def analyze(config, name, task, system, schema, payload):
    fields = _configured(config, name)
    key = _saved_key(name, fields)
    prompt = task + "\n\n" + payload.decode("utf-8")
    return _call(fields["format"], fields, key, config["analysis_timeout_sec"], system, prompt, schema)


def test_connection(config, entry, key=None):
    fields, key = _prepare(config, entry, key)
    _call(fields["format"], fields, key, config.get("analysis_timeout_sec", 180))


def fetch_models(config, entry, key=None):
    fields, key = _prepare(config, entry, key, discovery=True)
    return _call(fields["format"], fields, key, config.get("analysis_timeout_sec", 180), discovery=True)
