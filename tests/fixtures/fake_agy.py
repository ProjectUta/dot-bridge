import json

from fake_backend_io import read_request


args, mode, report = read_request("--json-schema")
print(json.dumps({"event": "init", "init": {"tools": ["read_file"]}}))
if mode.startswith("tool:"):
    print(json.dumps({"event": "step_update", "step_update": {
        "step_type": "tool", "state": mode.split(":")[1], "tool_name": "read_file"}}))
if mode != "missing":
    result = {"status": "FAILED" if mode == "failed" else "SUCCESS", "structured_output": report}
    if mode == "error":
        result["error"] = "error"
    print(json.dumps({"event": "result", "result": result}))
