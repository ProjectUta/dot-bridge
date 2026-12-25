"""Groups found on this device that are not added yet: a list the user joins from, nothing is joined by itself.

Two sources, shown as one list (view):
- folders on this device (look): the clones workdirs.groups finds, once a day at the time the groups' repositories are
  asked (invites.query_slot) and when the add panel opens; kept in state["discovered"];
- the repositories of the groups that are added (note): each scan notes the groups there are at the commit it has
  checked, in state["repo_groups"], so a new group shows up for the members of the repository's others.
Added groups and those the user ignored (settings: discovery_ignored) are left out each time it is shown, so one that
is left, or taken back from being ignored, is there again.

Finding reads names and Git's own files, never a letter, a status file or GROUP.md, and no words of a group are shown:
the repository, the group's folder name and where it was found are all there is. Joining goes the usual way
(groupadmin.add_group): fetched from GitHub, and reviewed before anything in it is analysed or answered.
"""
import time

from . import settings as prefs, workdirs
from .bridgeroot import group_roots, subgroup_name
from .gitio import GitError
from .groups import group_github, group_key, normalize
from .repoinfo import PRIVATE

FIELDS = {"github", "subgroup", "branch", "folder"}   # of a group found in a folder (workdirs.groups)


def _key(github, subgroup):
    """The key the group will have when it is added; ValueError when there can be none like it."""
    entry = dict(github=github) if subgroup is None else dict(github=github, subgroup=subgroup)
    normalize(entry)
    return entry["key"]


def _split(key):
    """A key as (repository, folder name; None for its default group)."""
    parts = key.split("/", 2)
    return "/".join(parts[:2]), parts[2] if len(parts) == 3 else None


def _hidden(config, settings):
    """The keys, casefolded, of the groups that are added or ignored."""
    return ({group_key(repo).casefold() for repo in config["repos"]}
            | prefs.value(settings, "discovery_ignored").keys())


def _rows(discovered):
    """The groups look has kept, by casefolded key, without what a damaged state.json has in their place."""
    rows = {}
    for row in discovered.get("items") or ():
        if isinstance(row, dict) and row.keys() >= FIELDS:
            try:
                rows[_key(row["github"], row["subgroup"]).casefold()] = row
            except ValueError:
                pass
    return rows


def look(config, store, root, *, now=None):
    """Looks for clones on this device now and keeps what it finds; root: the installation. A look that was cut short
    (workdirs.groups) says nothing of what it did not get to: what was found before stays. Nothing is written when
    nothing has changed (a write wakes the windows), but for the first look of a day."""
    settings = prefs.load(store.data)
    hidden = _hidden(config, settings)
    items, more, whole = workdirs.groups(
        config["repos"], default=prefs.default_workdir(settings, root), data=store.data,
        passed=lambda github, subgroup: _key(github, subgroup).casefold() in hidden)
    now = time.time() if now is None else now
    before = store.read().get("discovered") or {}
    if not whole:
        items = list((_rows(before) | _rows(dict(items=items))).values())
        more = more or before.get("more") is True
    if not _due(before, now) and (before.get("items"), before.get("more")) == (items, more):
        return
    with store.edit() as state:
        state["discovered"] = dict(at=now, items=items, more=more)


def _due(discovered, now):
    from .invites import query_slot
    at = discovered.get("at")
    return not isinstance(at, (int, float)) or query_slot(at)[:10] != query_slot(now)[:10]


def daily(config, store, root, *, now=None):
    """look, at the first scan of a day."""
    now = time.time() if now is None else now
    if _due(store.read().get("discovered") or {}, now):
        look(config, store, root, now=now)


def note(store, key, git, sha, state):
    """state.repo_groups[key]: the folder names of the groups in the group's repository at the commit just checked
    (None: the default group), from the tree alone. Kept as it was when that cannot be read. state: a copy read in
    this scan (nothing else writes the table)."""
    try:
        names = sorted(map(subgroup_name, group_roots(git, sha)), key=lambda name: name or "")
    except (GitError, OSError, ValueError):
        return
    if state.get("repo_groups", {}).get(key) != names:
        with store.edit() as live:
            live.setdefault("repo_groups", {})[key] = names


def view(config, state, settings):
    """{"items": the groups to offer, at most workdirs.GROUPS, "more": whether there are more, "ignored": those the
    user ignored, by name}. An item: key, github, subgroup (None: the default group), branch (None: not known),
    folder (None: found in the repository of a group that is added; asked on the branch that group is on, the
    default group's first). An ignored one: key, github, subgroup."""
    hidden, items = _hidden(config, settings), []

    def offer(github, subgroup, branch, folder):
        try:
            key = _key(github, subgroup)
        except ValueError:   # a damaged state.json (repo_groups)
            return
        if key.casefold() not in hidden:
            hidden.add(key.casefold())
            items.append(dict(key=key, github=github, subgroup=subgroup, branch=branch, folder=folder))

    noted = state.get("repo_groups") or {}
    for repo in sorted(config["repos"], key=lambda repo: bool(repo.get("subgroup"))):
        if group_github(repo):
            for subgroup in noted.get(group_key(repo)) or ():
                offer(group_github(repo), subgroup, repo.get("branch"), None)
    found = state.get("discovered") or {}
    for row in _rows(found).values():
        offer(row["github"], row["subgroup"], row["branch"], row["folder"])
    ignored = [key for key in prefs.value(settings, "discovery_ignored").values() if isinstance(key, str)]
    return dict(items=items[:workdirs.GROUPS], more=len(items) > workdirs.GROUPS or found.get("more") is True,
                ignored=[dict(key=key, github=github, subgroup=subgroup)
                         for key in sorted(ignored, key=str.casefold) for github, subgroup in [_split(key)]])


def ignore(data, key, on):
    """Leaves the group out of the list (on), or takes that back. Returns the key as it was read."""
    key = _key(*_split(key))
    prefs.update_group(data, "discovery_ignored", key.casefold(), lambda _: key if on else None)
    return key


def one_click(result):
    """Whether a check (groupadmin.add_group, dry_run) lets the group be joined without looking at it first: it can be
    joined with write access, by this version, and its repository is known to be private. Of a repository whose
    groups the check lists, its default group is meant: joining without a group's name joins that one."""
    if result.get("exposure") != PRIVATE:
        return False
    if result.get("code") == "groups":
        return any(row["group"] is None and row["status"] == "将加入" for row in result["groups"])  # i18n: wire
    return result.get("code") == "ready"
