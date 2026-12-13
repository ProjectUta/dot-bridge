"""Check the bridge catalog, or append a release before staging with --notes TEXT."""
import argparse
import hashlib
import json
from pathlib import Path
import re


def catalog(root, notes=None):
    template = root / "bridge-template"
    path = root / "swall/bridge_templates.json"
    raw = (template / "VERSION").read_bytes()
    if not re.fullmatch(rb"[1-9][0-9]*\n?", raw):
        raise SystemExit("Invalid bridge-template/VERSION")
    major = int(raw)
    hashes = {}
    for name in ("PROTOCOL.md", "TEMPLATE.md"):
        data = (template / name).read_bytes()
        if not data or b"{{" in data:
            raise SystemExit(f"Expected a static template in {name}")
        data.decode("utf-8")
        hashes[name] = hashlib.sha256(data).hexdigest()
    rows = json.loads(path.read_text("utf-8")) if path.exists() else []
    previous = None
    for row in rows:
        m, n = row["major"], row["minor"]
        expected = 0 if previous is None or m != previous["major"] else previous["minor"] + 1
        if (type(m) is not int or type(n) is not int or m < 1 or n != expected
                or previous and m not in (previous["major"], previous["major"] + 1)
                or not row["notes"].strip() or row["sha256"].keys() != hashes.keys()
                or any(not re.fullmatch("[0-9a-f]{64}", h) for h in row["sha256"].values())):
            raise SystemExit("Invalid bridge template history")
        previous = row
    if previous and previous["major"] == major and previous["sha256"] == hashes:
        if rows[0]["major"] != max(1, major - 1):
            raise SystemExit("Keep exactly the current and previous bridge majors")
        return
    if not notes or not notes.strip():
        raise SystemExit("Stale bridge_templates.json. Run bridge_catalog.py --notes TEXT before release")
    if major not in ((previous["major"], previous["major"] + 1) if previous else (1,)):
        raise SystemExit("Bridge major must advance by one")
    minor = previous["minor"] + 1 if previous and previous["major"] == major else 0
    rows = [r for r in rows if r["major"] >= major - 1]
    rows.append(dict(major=major, minor=minor, sha256=hashes, notes=notes.strip()))
    path.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--notes")
    catalog(Path(__file__).resolve().parents[1], parser.parse_args().notes)
