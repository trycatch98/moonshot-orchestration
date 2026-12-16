#!/usr/bin/env python3
"""Manage the Moonshot skill on local hosts and initialize a personal profile."""

import argparse
from contextlib import ExitStack, contextmanager, nullcontext
from dataclasses import dataclass
from datetime import datetime, timezone
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import tempfile
from typing import Optional


TARGETS = {
    "antigravity": ".gemini/config",
    "claude": ".claude",
    "codex": ".codex",
    "cursor": ".cursor",
    "agents": ".agents",
}
SKILL = "skills/moonshot-orchestration"
RULE = "rules/moonshot-orchestration.md"
STATE = ".config/moonshot-orchestration"
PROFILE_TEMPLATE = "profiles/profile.example.md"
PROFILE_DEST = STATE + "/profile.md"
STAMP = re.compile(r"\d{8}T\d{12}Z")


def checked(root, relative):
    """Reject symlinks, spelling mismatches and non-directory parents."""
    path = root
    for part in Path(relative).parts:
        if path.exists() and not path.is_dir():
            raise ValueError(f"Expected a directory: {path}")
        path /= part
        if path.is_symlink():
            raise ValueError(f"Refusing to follow a symbolic link: {path}")
        if path.exists() and part not in {p.name for p in path.parent.iterdir()}:
            raise ValueError(f"Path spelling differs on disk: {path}")
    return path


@contextmanager
def home_lock(home):
    """Keep one stable lock file so waiting writers all lock the same inode."""
    path = checked(home, STATE + "/.sync.lock")
    with ExitStack() as stack:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
            fd = os.open(path, flags, 0o600)
            stack.callback(os.close, fd)
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or not os.path.samestat(info, path.lstat()):
                raise ValueError(f"Expected a regular lock file: {path}")
            if os.name == "posix":
                import fcntl
                fcntl.flock(fd, fcntl.LOCK_EX)
                stack.callback(fcntl.flock, fd, fcntl.LOCK_UN)
            elif os.name == "nt":
                import msvcrt
                # The first byte may be locked beyond EOF without writing it.
                msvcrt.locking(fd, msvcrt.LK_LOCK, 1)
                stack.callback(msvcrt.locking, fd, msvcrt.LK_UNLCK, 1)
            else:
                raise ValueError(f"Exclusive locking is unsupported on {os.name}: {path}")
        except (ImportError, AttributeError, OSError) as error:
            raise ValueError(f"Cannot acquire exclusive lock {path}: {error}") from error
        yield


def reject_overlap(source, dest):
    if dest == source or dest in source.parents or source in dest.parents:
        raise ValueError(f"Repository content and destination overlap: {dest}")


def hashes(path, item):
    """Map files to SHA-256 and empty directories to null. None means absent."""
    if path.is_symlink():
        raise ValueError(f"Unexpected symbolic link: {path}")
    if not path.exists():
        return None
    if item == SKILL and not path.is_dir():
        raise ValueError(f"Expected a skill directory: {path}")
    if item != SKILL and not path.is_file():
        kind = "rule" if item == RULE else "regular"
        raise ValueError(f"Expected a {kind} file: {path}")
    result = {}

    def visit(entry):
        if entry.is_symlink():
            raise ValueError(f"Unexpected symbolic link: {entry}")
        if entry.is_dir():
            children = sorted(entry.iterdir())
            if not children and entry != path:
                result[str(entry.relative_to(path)) + "/"] = None
            for child in children:
                visit(child)
        elif entry.is_file():
            result[str(entry.relative_to(path))] = hashlib.sha256(entry.read_bytes()).hexdigest()
        else:
            raise ValueError(f"Expected a regular file: {entry}")

    visit(path)
    return result


def verify(path, item, expected):
    if hashes(path, item) != expected:
        raise ValueError(f"SHA-256 verification failed: {path}")


def copy_verified(source, dest, item, expected):
    dest.parent.mkdir(parents=True, exist_ok=True)
    if item == SKILL:
        shutil.copytree(source, dest, symlinks=True)
    else:
        shutil.copy2(source, dest, follow_symlinks=False)
    verify(dest, item, expected)


def read_json(path):
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object: {path}")
    return value


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if read_json(path) != data:
        raise ValueError(f"Could not verify {path}")


def load_backup(directory, target, stamp):
    if stamp is None:
        snapshots = directory.iterdir() if directory.is_dir() else ()
        choices = (p.name for p in snapshots if STAMP.fullmatch(p.name)
                   and not p.is_symlink() and (p / target / "backup.json").is_file())
        stamp = max(choices, default="")
    if not STAMP.fullmatch(stamp):
        raise ValueError(f"No matching backup for {target}. Use a timestamp from {directory}.")
    root = checked(directory, f"{stamp}/{target}")
    record = read_json(checked(root, "backup.json"))
    allowed = {SKILL, RULE} if target == "antigravity" else {SKILL}
    if not record or not set(record) <= allowed:
        raise ValueError(f"Invalid backup contents: {root}")
    for item, info in record.items():
        if not isinstance(info, dict) or set(info) != {"hashes", "baseline"}:
            raise ValueError(f"Invalid backup entry: {item}")
        verify(checked(root, item), item, info["hashes"])
    return root, record


@dataclass
class Change:
    target: str
    item: str
    dest: Path
    source: Path
    before: Optional[dict]
    after: Optional[dict]
    baseline: Optional[dict]
    new_baseline: Optional[dict]

    def check_unchanged(self):
        if hashes(self.dest, self.item) != self.before:
            raise ValueError(f"File changed during sync: {self.dest}")

    def status(self):
        if self.before == self.after:
            return "in-sync"
        if self.before is None:
            return "not-installed"
        if self.before == self.baseline:
            return "outdated"
        if self.baseline is None or self.after != self.baseline:
            return "conflict"
        return "modified-locally"

    def diff(self):
        before, after = self.before or {}, self.after or {}
        for name in sorted(before.keys() | after.keys()):
            if name in before and name in after and before[name] == after[name]:
                continue
            label = str(Path(self.item) / name)
            if name.endswith("/"):
                action = "removed" if name in before else "added"
                print(f"Empty directory {action}: {label}")
                continue
            left = (self.dest / name).read_bytes() if name in before else b""
            right = (self.source / name).read_bytes() if name in after else b""
            if b"\0" in left + right:
                print(f"Binary file changed: {label}")
                continue
            lines = difflib.unified_diff(
                left.decode("utf-8", "replace").splitlines(keepends=True),
                right.decode("utf-8", "replace").splitlines(keepends=True),
                fromfile=f"installed/{label}" if name in before else "/dev/null",
                tofile=f"proposed/{label}" if name in after else "/dev/null",
            )
            print("".join(line if line.endswith("\n") else line + "\n" for line in lines)
                  or f"Empty file added or removed: {label}\n", end="")


def plan(args, target, state, backups):
    base = checked(args.home, TARGETS[target])
    source = args.repo
    items = [SKILL]
    if args.command == "restore":
        source, items = load_backup(backups, target, args.backup)
        if args.no_rule:
            items.pop(RULE, None)
            if not items:
                raise ValueError("Nothing to restore with --no-rule. This backup only contains the rule.")
    elif target == "antigravity" and not args.no_rule:
        items.append(RULE)
    changes = []
    for item in items:
        dest = checked(base, item)
        original = args.repo / item
        if args.command != "status":
            reject_overlap(original, dest)
        before = hashes(dest, item)
        baseline = state.get(item)
        origin = source / item
        if args.command == "restore":
            after = items[item]["hashes"]
            new_baseline = items[item]["baseline"]
        elif args.command == "uninstall":
            after = new_baseline = None
        else:
            after = new_baseline = hashes(checked(source, item), item)
            if after is None or (item == SKILL and "SKILL.md" not in after):
                raise ValueError(f"Missing source content: {origin}")
        changes.append(Change(target, item, dest, origin, before, after, baseline, new_baseline))
    return changes


def back_up(changes, directory):
    targets = {c.target for c in changes if c.before is not None}
    if not targets:
        return None
    directory.mkdir(parents=True, exist_ok=True)
    while True:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        pending = directory / ("pending-" + stamp)
        final = directory / stamp
        if not pending.exists() and not pending.is_symlink() and not final.exists() and not final.is_symlink():
            break
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        root = Path(tmp) / "snapshot"
        for target in sorted(targets):
            record = {}
            for change in changes:
                if change.target != target:
                    continue
                item = change.item
                record[item] = {"hashes": change.before, "baseline": change.baseline}
                if change.before is not None:
                    copy_verified(change.dest, root / target / item, item, change.before)
            write_json(root / target / "backup.json", record)
        root.rename(pending)
    return pending, final


def commit_backup(backup_pair):
    """Publish a pending backup only after the operation has committed."""
    if backup_pair is None:
        return None
    pending, final = backup_pair
    try:
        while final.exists() or final.is_symlink():
            final = final.with_name(datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
        return pending.rename(final)
    except OSError as error:
        print(f"Warning: committed changes, but backup remains at {pending} ({error})", file=sys.stderr)
        return pending


def mark_failed(backup_pair):
    """Retain the snapshot for inspection without making it a restore candidate."""
    if backup_pair is None:
        return
    pending, final = backup_pair
    if not pending.exists():
        return
    base = "failed-" + final.name
    candidate = final.with_name(base)
    suffix = 1
    while candidate.exists() or candidate.is_symlink():
        candidate = final.with_name(f"{base}-{suffix}")
        suffix += 1
    try:
        failed = pending.rename(candidate)
        print(f"Rolled back. Failed operation backup: {failed}", file=sys.stderr)
    except OSError as error:
        print(f"Rolled back. Pending backup retained at {pending} ({error})", file=sys.stderr)


def apply(changes, state, state_path, backups):
    """Keep the originals as sibling backups until all hosts and state commit."""
    writes = [c for c in changes if c.before != c.after]
    with ExitStack() as stack:
        staged = []
        for change in writes:
            parent = change.dest.parent
            parent.mkdir(parents=True, exist_ok=True)
            temp = Path(stack.enter_context(
                tempfile.TemporaryDirectory(dir=parent, prefix=".moonshot-stage-")))
            if change.after is not None:
                copy_verified(change.source, temp / "new", change.item, change.after)
            staged.append((change, temp))
        backup_pair = back_up(writes, backups)
        applied = []
        try:
            state_path.parent.mkdir(parents=True, exist_ok=True)
            pending = Path(stack.enter_context(
                tempfile.TemporaryDirectory(dir=state_path.parent))) / state_path.name
            for change in changes:
                entries = state.setdefault(change.target, {})
                if change.new_baseline is None:
                    entries.pop(change.item, None)
                else:
                    entries[change.item] = change.new_baseline
                if not entries:
                    del state[change.target]
            write_json(pending, state)

            for change, temp in staged:
                change.check_unchanged()
                if change.before is not None:
                    change.dest.rename(temp / "original")
                applied.append((change, temp))
                if change.after is not None:
                    (temp / "new").rename(change.dest)
                verify(change.dest, change.item, change.after)
            pending.replace(state_path)
        except BaseException:
            errors = []
            for change, temp in reversed(applied):
                try:
                    if change.dest.exists() or change.dest.is_symlink():
                        change.dest.rename(temp / "failed")
                    if change.before is not None:
                        (temp / "original").rename(change.dest)
                    verify(change.dest, change.item, change.before)
                except (OSError, ValueError) as error:
                    errors.append(str(error))
            if errors:
                raise ValueError(f"Rollback failed. Check {backups}: {'; '.join(errors)}")
            mark_failed(backup_pair)
            raise
        committed = commit_backup(backup_pair)
        if committed:
            print(f"Backup: {committed}")


def report_profile(home):
    dest = home / PROFILE_DEST
    try:
        checked(home, PROFILE_DEST)
        if not stat.S_ISREG(dest.stat().st_mode):
            print(f"profile: invalid ({dest} is not a regular file)")
            return
        status = "configured" if dest.read_text(encoding="utf-8").strip() else "empty"
        print(f"profile: {status} ({dest})")
    except FileNotFoundError:
        print(f"profile: not-configured (run init-profile to create {dest})")
    except (OSError, UnicodeError):
        print(f"profile: unreadable ({dest})")


def init_profile(args):
    """Keep the profile independent of host selection and sync-state.json."""
    dest = checked(args.home, PROFILE_DEST)
    item = dest.name
    before = hashes(dest, item)
    if before is not None and not args.force:
        raise ValueError(f"Your personal profile is preserved at {dest}. "
                         "Use --force only to back up and reset it from the template.")
    source = checked(args.repo, PROFILE_TEMPLATE)
    after = hashes(source, item)
    if after is None:
        raise ValueError(f"Missing profile template: {source}")
    change = Change("profile", item, dest, source, before, after, None, None)
    if before is not None:
        backups = checked(args.home, STATE + "/backups")
    if args.dry_run:
        change.diff()
        print("Dry run complete. No changes made.")
        return

    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".moonshot-stage-") as tmp:
        staged = Path(tmp) / "new"
        copy_verified(source, staged, item, after)
        staged.chmod(0o600)
        backup_pair = back_up([change], backups) if before is not None else None
        published = False
        try:
            if backup_pair is None:
                # Publish without overwriting a file created since the initial check.
                os.link(staged, dest)
            else:
                original = backup_pair[0] / change.target / item
                change.check_unchanged()
                staged.replace(dest)
            published = True
            verify(dest, item, after)
        except BaseException:
            if published and backup_pair is None:
                dest.unlink(missing_ok=True)
            elif published:
                copy_verified(original, staged, item, before)
                staged.replace(dest)
                verify(dest, item, before)
            mark_failed(backup_pair)
            raise
        committed = commit_backup(backup_pair)
        if committed:
            print(f"Backup: {committed / change.target / item}")
    action = "created" if before is None else "reset"
    print(f"profile: {action} {dest}")


def parse_target_args(args):
    names = [part.strip() for group in args.targets for part in group.split(",")]
    if args.command in ("restore", "uninstall") and "auto" in names:
        raise ValueError(f"{args.command} does not accept auto. Specify explicit hosts "
                         "with --target or --targets.")
    if not names:
        if args.command in ("restore", "uninstall"):
            raise ValueError(f"{args.command} requires --target or --targets.")
        return True, []
    if names == ["auto"]:
        return True, []
    if not set(names) <= TARGETS.keys():
        raise ValueError("Select auto alone or one or more of: " + ", ".join(TARGETS))
    return False, list(dict.fromkeys(names))


def resolve_targets(args, auto, names):
    if auto:
        names = [t for t, path in TARGETS.items() if (args.home / path).is_dir()]
    else:
        names = list(names)

    # Codex discovers both roots. Prefer the shared location for new installs
    # and keep a single existing installation in its original location.
    roots = {name: args.home / TARGETS[name] / SKILL for name in ("agents", "codex")}
    if set(names).intersection(roots):
        present = {name for name, path in roots.items() if path.exists() or path.is_symlink()}
        if auto and roots.keys() <= set(names) and len(present) < 2:
            names.remove("agents" if "codex" in present else "codex")
        if len(present) == 2:
            print(f"Warning: Codex can discover duplicate skills at {roots['agents']} "
                  f"and {roots['codex']}.", file=sys.stderr)
        for sibling in sorted(present.difference(names)):
            print(f"Warning: Codex also discovers {roots[sibling]}. "
                  "This copy will remain in place.", file=sys.stderr)
    return names


def run(args):
    mutating = args.command in ("install", "restore", "uninstall", "init-profile") and not args.dry_run
    lock = home_lock(args.home) if mutating else nullcontext()
    if args.command == "init-profile":
        reject_overlap(args.repo, args.home / PROFILE_DEST)
        with lock:
            return init_profile(args)
    auto, requested = parse_target_args(args)
    with lock:
        names = resolve_targets(args, auto, requested)
        return sync_hosts(args, names)


def sync_hosts(args, names):
    if not names:
        print("No existing host configuration directories found.")
        if args.command == "status":
            report_profile(args.home)
        return

    state_path = checked(args.home, STATE + "/sync-state.json")
    backups = checked(args.home, STATE + "/backups")
    state = read_json(state_path) if state_path.exists() else {}
    pending = []
    refused = []
    for target in names:
        entries = state.get(target, {})
        if not isinstance(entries, dict):
            raise ValueError(f"Invalid state for {target}: {state_path}")
        try:
            changes = plan(args, target, entries, backups)
        except (OSError, ValueError) as error:
            print(f"{target}: conflict ({error})")
            refused.append(target)
            continue
        if args.command == "status":
            priority = ["in-sync", "not-installed", "outdated", "modified-locally", "conflict"]
            print(f"{target}: {max((c.status() for c in changes), key=priority.index)}")
        for change in changes:
            if args.diff or args.dry_run:
                change.diff()
            if args.command == "status":
                continue
            if change.before == change.after and change.baseline == change.new_baseline:
                print(f"{target}: up-to-date ({change.item})")
                continue
            if change.before != change.after and change.before is not None and (
                    change.before != change.baseline and not args.force):
                refused.append(str(change.dest))
                print(f"{target}: {change.status()} ({change.item}). "
                      "Review local edits or use --force to back them up and replace them.")
                continue
            action = "record hashes" if change.before == change.after else args.command
            print(f"{target}: {action} {change.item}")
            pending.append(change)
    if args.command == "status":
        report_profile(args.home)
    if refused:
        raise ValueError("No changes made. Check: " + ", ".join(refused))
    if args.dry_run:
        print("Dry run complete. No changes made.")
    elif pending:
        apply(pending, state, state_path, backups)


def parse_args(argv):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)

    def common(p, dest, allow_auto=True):
        p.add_argument("--home", type=Path, default=argparse.SUPPRESS,
                       help="Home directory for host configurations, state and backups.")
        p.add_argument("--repo", type=Path, default=argparse.SUPPRESS,
                       help="Source repository (default: parent of scripts/).")
        if dest is None:
            return
        choices = (["auto"] if allow_auto else []) + list(TARGETS)
        p.add_argument("--target", dest=dest, metavar="HOST", action="append", default=argparse.SUPPRESS,
                       help="Host name (repeatable): " + ", ".join(choices))
        p.add_argument("--targets", dest=dest, metavar="HOST", action="extend", nargs="+",
                       default=argparse.SUPPRESS, help="Comma-separated or space-separated hosts.")

    common(parser, "global_targets")
    commands = parser.add_subparsers(dest="command")
    for name, help_text in [
        ("status", "Compare installed files and report profile status (default target: auto)."),
        ("install", "Install the skill and applicable rule (default target: auto)."),
        ("restore", "Restore a verified backup for the selected hosts."),
        ("uninstall", "Back up and remove Moonshot from the selected hosts."),
        ("init-profile", "Create a personal profile from the repository template."),
    ]:
        sub = commands.add_parser(name, help=help_text, description=help_text, allow_abbrev=False)
        common(sub, None if name == "init-profile" else "targets", allow_auto=name in ("status", "install"))
        if name == "status":
            sub.add_argument("--diff", action="store_true", help="Show unified file diffs.")
        else:
            force_help = ("Back up and reset the personal profile from the template."
                          if name == "init-profile" else
                          "Back up and replace locally changed or untracked content.")
            sub.add_argument("--force", action="store_true", help=force_help)
            sub.add_argument("--dry-run", action="store_true", help="Show changes without writing.")
        if name == "restore":
            sub.add_argument("--backup", help="Backup timestamp (default: latest per host).")
        if name != "init-profile":
            sub.add_argument("--no-rule", action="store_true", help="Skip the Antigravity rule.")
    parser.set_defaults(global_targets=[], targets=[], home=Path.home(), repo=Path(__file__).resolve().parents[1],
                        no_rule=False, diff=False, dry_run=False, force=False)
    # Parse the prefix separately so a leading --targets list cannot consume the verb.
    argv = sys.argv[1:] if argv is None else argv
    prefix = None
    for index, word in enumerate(argv):
        if word in commands.choices and (not index or argv[index - 1] not in ("--home", "--repo")):
            prefix = parser.parse_args(argv[:index])
            argv = argv[index:]
            break
    args = parser.parse_args(argv, namespace=prefix)
    if not args.command:
        parser.error("a command is required")
    args.targets = args.global_targets + args.targets
    if args.command == "init-profile" and args.targets:
        parser.error("init-profile does not accept --target or --targets")
    args.home = args.home.expanduser().resolve()
    args.repo = args.repo.expanduser().resolve()
    return args


def main(argv=None):
    try:
        run(parse_args(argv))
    except (OSError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
