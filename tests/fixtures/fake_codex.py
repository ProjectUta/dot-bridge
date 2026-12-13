import json
from pathlib import Path

from fake_backend_io import read_request


args, mode, report = read_request("--output-schema")
print(json.dumps({"type": "thread.started", "thread_id": "sample"}))
print(json.dumps({"type": "turn.started"}))
if mode.startswith("tool:"):
    print(json.dumps({"type": "item.started", "item": {"type": mode.split(":")[1], "id": "0"}}))
print(json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": json.dumps(report)}}))
print(json.dumps({"type": "turn.completed"}))
Path(args[args.index("-o") + 1]).write_text(json.dumps(report), encoding="utf-8")
