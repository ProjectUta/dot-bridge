"""Check public filenames and contents without printing matching text.

Literal fragments keep the rules themselves scannable. No file is exempt.
"""
import argparse
import hashlib
import io
from pathlib import Path
import re
import subprocess

REPO = Path(__file__).resolve().parents[1]
REVIEWS = "release/reviewed-binaries.txt"

DENY = [
    r"candy" r"towns", r"rabbi" r"tdobi", r"yasou" r"kyoku", r"vi" r"nny", r"kanek" r"onyan", r"summe" r"rnight", r"sun" r"fhs",
    r"uta-" r"ritsu", r"ai-gro" r"upchat", r"rvc-o" r"n-mac", r"svc-o" r"n-mac", r"\bAI" r"-GC\b", r"zhu" r"anz1", r"wdmz" r"jcjk",
    r"@gmail\.com", r"users\.noreply\.github\.com", r"[A-Z]:\\\\?(?:Users|ai-|groupchat)", r"/Users/[a-z]",
    r"groupchat safety" r" wall", r"ProjectUta" r"/(?!dot-bridge)",
]
# 为兼容已装用户保留的内部标识。
ALLOWED = [r"com\.rabbi" r"tdobi\.groupchatsafetywall(?:\.dotbridge)?(?![a-z0-9_.-])", r"ProjectUta\.GroupchatSafetyWall"]
# 只豁免测试样例里的完整用户名，保留路径其余部分和同一行的其他命中。
FAKE_USERS = ("alice", "canary", "canary x", "x canary", "John canary", "O'Brien canary", "x")
ALLOWED.append(r"(?:[A-Z]:\\\\?Users\\\\?|/Users/)(?:" + "|".join(map(re.escape, FAKE_USERS)) + r')(?=[/\\"]|$)')

# 仅放行指定文件里带引号的格式串和虚构示例，仍检查同一行的其他地址。
SAMPLE_EMAIL = '"42+sample-account@users.noreply.' 'github.com"'
REVIEWED_NOREPLY = {
    "swall/identity.py": 'f"{number}+{name}@users.noreply.' 'github.com"',
    "docs/API-client-v2.md": SAMPLE_EMAIL,
    "tests/test_toolrun.py": SAMPLE_EMAIL,
}

DENIED = re.compile("|".join(DENY), re.I)
EXCEPTIONS = re.compile("|".join(ALLOWED), re.I)


def check_files(files, reviews):
    """Check a mapping of repository-relative POSIX filenames to raw bytes."""
    binaries = {tuple(line.split("  ", 1)) for line in reviews.decode("utf-8").splitlines()}
    hits = []
    for name, data in sorted(files.items()):
        if DENIED.search(EXCEPTIONS.sub("", name)):
            hits.append(f"{name}: filename")
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            if (hashlib.sha256(data).hexdigest(), name) not in binaries:
                hits.append(f"{name}: unreviewed binary")
            continue
        literal = REVIEWED_NOREPLY.get(name)
        for number, line in enumerate(text.splitlines(), 1):
            check = line.replace(literal, "") if literal else line
            if DENIED.search(EXCEPTIONS.sub("", check)):
                hits.append(f"{name}:{number}: denied text")
    return hits


def git(*args, data=None):
    return subprocess.check_output(["git", "-C", str(REPO), *args], input=data)


def read_tree(revision):
    # Resolve once. Check raw blobs too, even if export-ignore hides a path.
    tree = git("rev-parse", "--verify", "--end-of-options", revision + "^{tree}").strip().decode("ascii")
    objects = {}
    for entry in git("ls-tree", "-rz", tree).split(b"\0"):
        if entry:
            meta, name = entry.split(b"\t", 1)
            mode, _, oid = meta.split()
            name = name.decode("utf-8")
            if mode not in (b"100644", b"100755") or ".bridge" in Path(name.casefold()).parts:
                raise SystemExit(f"Unsupported tracked path: {name}")
            objects[name] = oid
    request = b"".join(oid + b"\n" for oid in objects.values())
    stream = io.BytesIO(git("cat-file", "--batch", data=request))
    files = {}
    for name, oid in objects.items():
        actual, kind, size = stream.readline().split()
        files[name] = stream.read(int(size))
        if actual != oid or kind != b"blob" or stream.read(1) != b"\n":
            raise SystemExit("Invalid Git blob response")
    return tree, files


def working_files(include_untracked=False):
    options = ["--others", "--exclude-standard", "--exclude=.bridge/"] if include_untracked else []
    paths = git("ls-files", "-z", "--cached", *options).decode("utf-8").split("\0")
    files = {}
    for name in filter(None, paths):
        path = REPO / name
        if ".bridge" in Path(name.casefold()).parts or path.is_symlink() or not path.is_file():
            raise SystemExit(f"Cannot scan tracked path: {name}")
        files[name] = path.read_bytes()
    return files


def scan_worktree(include_untracked=False):
    return check_files(working_files(include_untracked), (REPO / REVIEWS).read_bytes())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--include-untracked", action="store_true", help="also scan new, non-ignored files")
    hits = scan_worktree(parser.parse_args().include_untracked)
    for hit in hits:
        print(hit)
    print(f"Public check: {len(hits)} hits")
    return int(bool(hits))


if __name__ == "__main__":
    raise SystemExit(main())
