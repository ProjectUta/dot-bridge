"""Record the simulated CLI boundary without persisting credentials."""
import json
import os
from pathlib import Path
import sys
import time


def read_request(schema_flag):
    record, mode, *args = sys.argv[1:]
    def load(flag):
        return json.loads(Path(args[args.index(flag) + 1]).read_text(encoding="utf-8"))

    schema = load(schema_flag)
    request = {"args": args, "stdin": sys.stdin.buffer.read().decode("utf-8"),
               "cwd": os.getcwd(), "files": os.listdir(), "env_keys": sorted(os.environ),
               "schema": schema}
    if "--settings" in args:
        request["settings"] = load("--settings")
    Path(record).write_text(json.dumps(request), encoding="utf-8")
    if mode == "timeout":
        time.sleep(60)
    if mode == "exit":
        sys.exit(3)
    report = {"said": "hello", "did": "nothing", "situation": "unknown", "differs": "", "risk_level": "low",
              "suspicious_instructions": [], "translated_body": "Translated letter",
              "translated_title": "Translated title"}
    if set(schema["required"]) == {"summary", "detail"}:
        report = {"summary": "change", "detail": "file changed"}
    return args, mode, {} if mode == "invalid" else report
