"""Exercise the sync CLI against real files under disposable home directories."""

import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/sync.py"
REPO = SCRIPT.parents[1]
ROOTS = {
    "antigravity": ".gemini/config",
    "claude": ".claude",
    "codex": ".codex",
    "cursor": ".cursor",
    "agents": ".agents",
}
SKILL = Path("skills/moonshot-orchestration")
RULE = Path("rules/moonshot-orchestration.md")
DOC = SKILL / "SKILL.md"
STATE = Path(".config/moonshot-orchestration")


def put(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def hashes(root):
    return {
        str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in [root, *root.rglob("*")] if path.is_file()
    }


def snapshot(root):
    # Directory timestamps also catch temporary entries created and then removed.
    return hashes(root), {
        str(path.relative_to(root)): (path.lstat().st_ino, path.lstat().st_mtime_ns)
        for path in [root, *root.rglob("*")]
    }


def load_module(path):
    spec = importlib.util.spec_from_file_location(path.stem + "_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SyncTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="sync test ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.home = self.root / "사용자 home"
        self.repo = self.root / "원본 repo"
        self.home.mkdir()
        self.fallback = self.root / "unused home"
        self.fallback.mkdir()
        put(self.repo / DOC, "# Version one\n")
        put(self.repo / SKILL / "references/01 guide.md", "First\n")
        put(self.repo / SKILL / "references/03 참고.MD", "Third\n")
        put(self.repo / RULE, "Always on\n")
        put(self.repo / "README.ko.md", "# 사용법\n")
        self.template = self.repo / "profiles/profile.example.md"
        put(self.template, "# Personal profile\n기본 설정\n")
        self.profile = self.home / STATE / "profile.md"
        self.lock = self.home / STATE / ".sync.lock"
        self.hosts = {name: self.home / rel for name, rel in ROOTS.items()}
        self.codex = self.hosts["codex"]
        self.gemini = self.hosts["antigravity"]
        self.backups = self.home / STATE / "backups"
        self.args = ["--home", str(self.home), "--repo", str(self.repo)]

    def cli(self, *args, ok=True, exit_code=None):
        result = subprocess.run(
            [sys.executable, "-B", str(SCRIPT), *self.args, *args],
            env=dict(os.environ, HOME=str(self.fallback)), cwd=self.root,
            capture_output=True, text=True,
        )
        output = result.stdout + result.stderr
        self.assertEqual(list(self.fallback.iterdir()), [])
        self.assertNotIn("Traceback", output)
        if exit_code is None:
            self.assertEqual(result.returncode == 0, ok, output)
        else:
            self.assertEqual(result.returncode, exit_code, output)
        return output

    def seed_neighbors(self):
        for host in self.hosts.values():
            put(host / "skills/other-skill/SKILL.md", "Other skill\n")
            put(host / "rules/other-rule.md", "Other rule\n")
            put(host / "skills/moonshot-orchestration-old/keep", "Neighbor\n")
            put(host / "rules/moonshot-orchestration.md.bak", "Previous\n")
        return {p: snapshot(p) for p in self.home.rglob("*")
                if p.name in ("other-skill", "other-rule.md",
                              "moonshot-orchestration-old", "moonshot-orchestration.md.bak")}

    def test_dry_run_has_diffs_and_no_writes(self):
        before = snapshot(self.root)
        output = self.cli("install", "--targets", "antigravity,codex", "--dry-run")
        self.assertIn("SKILL.md", output)
        self.assertIn("+# Version one", output)
        self.assertEqual(snapshot(self.root), before)

    def test_every_read_only_command_leaves_fresh_home_untouched(self):
        before = snapshot(self.root)
        self.cli("status", "--target", "codex")
        self.cli("init-profile", "--dry-run")
        for command in ("install", "uninstall", "restore"):
            self.cli(command, "--target", "codex", "--dry-run", ok=command != "restore")
        self.assertEqual(snapshot(self.root), before)

    def test_parallel_install_preserves_both_hosts_and_allows_updates(self):
        targets = ("codex", "claude")
        for number in range(10):
            with self.subTest(number=number):
                home = self.root / f"parallel {number}"
                home.mkdir()
                put(self.repo / DOC, f"Initial version {number}\n")
                command = [sys.executable, "-B", str(SCRIPT), "--home", str(home),
                           "--repo", str(self.repo), "install", "--target"]
                with contextlib.ExitStack() as stack:
                    processes = [stack.enter_context(subprocess.Popen(
                        [*command, target], cwd=self.root, env=dict(os.environ, HOME=str(self.fallback)),
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                    )) for target in targets]
                    for process in processes:
                        output, _ = process.communicate(timeout=30)
                        self.assertEqual(process.returncode, 0, output)
                state = home / STATE / "sync-state.json"
                self.assertEqual(set(json.loads(state.read_text())), set(targets))
                put(self.repo / DOC, f"Updated version {number}\n")
                output = self.cli("install", "--home", str(home), "--targets", *targets)
                self.assertNotIn("conflict", output)
                records = json.loads(state.read_text())
                for target in targets:
                    self.assertEqual(hashes(home / ROOTS[target] / SKILL), hashes(self.repo / SKILL))
                    self.assertEqual(records[target][SKILL.as_posix()], hashes(self.repo / SKILL))
                self.assertTrue((home / STATE / ".sync.lock").is_file())

    def test_lock_symlink_blocks_mutations_even_with_force(self):
        self.lock.parent.mkdir(parents=True)
        for dest in (self.template, self.root / "missing"):
            self.lock.symlink_to(dest)
            before = snapshot(self.root)
            for command in ("install", "uninstall", "restore", "init-profile"):
                targets = [] if command == "init-profile" else ["--target", "codex"]
                output = self.cli(command, *targets, "--force", exit_code=1)
                self.assertIn("symbolic link", output)
                self.assertIn(str(self.lock), output)
            self.assertEqual(snapshot(self.root), before)
            self.lock.unlink()

    @unittest.skipUnless(os.name == "posix", "POSIX file locking")
    def test_lock_failure_stops_before_state_is_read(self):
        import fcntl
        sync = self.load_sync()
        put(self.lock, "")
        put(self.home / STATE / "sync-state.json", "{}")
        before = snapshot(self.root)
        errors = io.StringIO()
        with mock.patch.object(fcntl, "flock", side_effect=OSError("Cannot lock")), \
                mock.patch.object(sync, "read_json") as read, contextlib.redirect_stderr(errors):
            self.assertEqual(sync.main(self.args + ["install", "--target", "codex"]), 1)
            read.assert_not_called()
        self.assertIn(str(self.lock), errors.getvalue())
        self.assertEqual(snapshot(self.root), before)

    def test_profile_status_without_hosts_and_dry_run_make_no_writes(self):
        before = snapshot(self.root)
        status = self.cli("status")
        self.assertIn("No existing host configuration directories found.", status)
        self.assertIn(f"profile: not-configured (run init-profile to create {self.profile})", status)
        output = self.cli("init-profile", "--dry-run")
        self.assertIn("--- /dev/null\n+++ proposed/profile.md", output)
        self.assertIn("+기본 설정", output)
        self.assertIn("Dry run complete. No changes made.", output)
        self.assertEqual(snapshot(self.root), before)

    def test_profile_creation_and_read_only_status(self):
        source = snapshot(self.repo)
        self.args = []
        output = self.cli("init-profile", "--repo", str(self.repo), "--home", str(self.home))
        self.assertIn(f"profile: created {self.profile}", output)
        self.assertEqual(hashes(self.profile), hashes(self.template))
        self.assertEqual(set(self.profile.parent.iterdir()), {self.lock, self.profile})
        self.assertEqual(snapshot(self.repo), source)
        self.args = ["--home", str(self.home), "--repo", str(self.repo)]
        before = snapshot(self.root)
        for args in ((), ("--target", "codex", "--diff")):
            status = self.cli("status", *args)
            self.assertTrue(status.rstrip().endswith(f"profile: configured ({self.profile})"))
            self.assertNotIn("기본 설정", status)
            self.assertEqual(snapshot(self.root), before)

    def test_status_distinguishes_empty_and_unreadable_profiles(self):
        for content in ("", " \n\t  \n"):
            put(self.profile, content)
            before = snapshot(self.root)
            self.assertIn(f"profile: empty ({self.profile})", self.cli("status"))
            self.assertEqual(snapshot(self.root), before)
        put(self.profile, "Private settings\n")
        before = snapshot(self.profile)
        self.addCleanup(self.profile.chmod, 0o600)
        self.profile.chmod(0)
        if os.access(self.profile, os.R_OK):
            # Privileged accounts can read mode 000. Simulate a denied read there.
            output = io.StringIO()
            with mock.patch.object(Path, "read_text", side_effect=PermissionError), \
                    contextlib.redirect_stdout(output):
                self.load_sync().report_profile(self.home)
            status = output.getvalue()
        else:
            status = self.cli("status")
        self.assertIn(f"profile: unreadable ({self.profile})", status)
        self.profile.chmod(0o600)
        self.assertEqual(snapshot(self.profile), before)

    def test_profile_refuses_to_overwrite_even_an_unedited_copy(self):
        self.cli("init-profile")
        for data in (self.template.read_text(encoding="utf-8"), "My settings\n"):
            put(self.profile, data)
            before = snapshot(self.root)
            output = self.cli("init-profile", ok=False)
            for hint in ("Error:", "preserved", "--force", "back up", "reset"):
                self.assertIn(hint, output)
            self.assertEqual(snapshot(self.root), before)

    def test_profile_force_previews_then_backs_up_and_resets(self):
        put(self.profile, "내 설정\n")
        original = hashes(self.profile)
        put(self.profile.parent / "profile.md.bak", "Keep this\n")
        put(self.profile.parent / "sync-state.json", "{}\n")
        neighbors = {p: snapshot(p) for p in self.profile.parent.iterdir() if p != self.profile}
        before = snapshot(self.root)
        preview = self.cli("init-profile", "--force", "--dry-run")
        self.assertIn("--- installed/profile.md\n+++ proposed/profile.md", preview)
        self.assertIn("-내 설정", preview)
        self.assertIn("+기본 설정", preview)
        self.assertIn("Dry run complete. No changes made.", preview)
        self.assertEqual(snapshot(self.root), before)
        output = self.cli("init-profile", "--force")
        stamp, = self.backups.iterdir()
        self.assertRegex(stamp.name, r"^\d{8}T\d{12}Z$")
        backup = stamp / "profile/profile.md"
        self.assertIn(str(backup), output)
        self.assertIn(f"profile: reset {self.profile}", output)
        self.assertEqual(hashes(backup), original)
        self.assertEqual(hashes(self.profile), hashes(self.template))
        self.assertEqual(neighbors, {p: snapshot(p) for p in neighbors})

    def test_host_changes_leave_personal_profile_untouched(self):
        put(self.profile, "Do not sync this file\n")
        before = snapshot(self.profile)
        self.cli("install", "--targets", *ROOTS)
        self.assertEqual(snapshot(self.profile), before)
        put(self.repo / DOC, "Next version\n")
        for command in ("install", "restore", "uninstall"):
            self.cli(command, "--targets", *ROOTS, "--force")
            self.assertEqual(snapshot(self.profile), before)
        self.assertEqual(list(self.home.rglob("profile.md")), [self.profile])

    def test_profile_rejects_host_options_before_and_after_command(self):
        before = snapshot(self.root)
        for flag in ("--target", "--targets"):
            for args in ((flag, "codex", "init-profile"), ("init-profile", flag, "codex")):
                with self.subTest(args=args):
                    output = self.cli(*args, ok=False)
                    self.assertIn(flag, output)
                    self.assertNotIn("invalid choice", output)
                    self.assertEqual(snapshot(self.root), before)

    def test_profile_rejects_symlinks_including_dangling_links(self):
        put(self.lock, "")
        for target in (self.template, self.root / "missing"):
            self.profile.symlink_to(target)
            before = snapshot(self.root)
            for args in (("status",), ("init-profile", "--force")):
                self.assertIn("symbolic link", self.cli(*args, ok=False))
                self.assertEqual(snapshot(self.root), before)
            self.profile.unlink()

    def test_profile_missing_wrong_case_or_unsafe_template_cannot_reset(self):
        put(self.lock, "")
        put(self.profile, "My only copy\n")
        self.template.rename(self.template.with_name("Profile.example.MD"))
        put(self.template.with_suffix(".txt"), "Wrong extension\n")
        before = snapshot(self.root)
        self.assertIn(str(self.template), self.cli("init-profile", "--force", ok=False))
        self.assertEqual(snapshot(self.root), before)
        self.template.with_name("Profile.example.MD").unlink()
        self.template.symlink_to(self.repo / "README.ko.md")
        before = snapshot(self.root)
        self.assertIn("symbolic link", self.cli("init-profile", "--force", ok=False))
        self.assertEqual(snapshot(self.root), before)
        self.template.unlink()
        self.template.mkdir()
        before = snapshot(self.root)
        self.assertIn(str(self.template), self.cli("init-profile", "--force", ok=False))
        self.assertEqual(snapshot(self.root), before)

    def test_profile_rejects_directory_backup_link_and_repo_overlap(self):
        put(self.lock, "")
        self.profile.mkdir(parents=True)
        put(self.profile / "important", "Keep\n")
        before = snapshot(self.root)
        self.assertIn(f"profile: invalid ({self.profile} is not a regular file)", self.cli("status"))
        self.assertIn(str(self.profile), self.cli("init-profile", "--force", ok=False))
        self.assertEqual(snapshot(self.root), before)
        (self.profile / "important").unlink()
        self.profile.rmdir()
        put(self.profile, "Private\n")
        self.backups.symlink_to(self.repo, target_is_directory=True)
        before = snapshot(self.root)
        self.assertIn("symbolic link", self.cli("init-profile", "--force", ok=False))
        self.assertIn("overlap", self.cli("init-profile", "--home", str(self.repo), ok=False))
        self.assertEqual(snapshot(self.root), before)

    def test_install_five_hosts_and_repeat_without_writes(self):
        neighbors = self.seed_neighbors()
        source = snapshot(self.repo)
        self.cli("install", "--targets", *ROOTS)
        for name, host in self.hosts.items():
            self.assertEqual(hashes(host / SKILL), hashes(self.repo / SKILL))
            self.assertEqual((host / RULE).exists(), name == "antigravity")
        self.assertEqual((self.gemini / RULE).read_bytes(), (self.repo / RULE).read_bytes())
        before = snapshot(self.root)
        self.assertIn("up-to-date", self.cli("install"))
        self.assertEqual(snapshot(self.root), before)
        self.assertEqual(snapshot(self.repo), source)
        self.assertEqual(neighbors, {p: snapshot(p) for p in neighbors})

    def test_auto_and_status_are_read_only(self):
        self.codex.mkdir()
        before = snapshot(self.root)
        output = self.cli("status", "--diff")
        self.assertIn("codex: not-installed", output)
        self.assertNotIn("claude:", output)
        self.assertEqual(snapshot(self.root), before)
        self.cli("install")
        self.assertFalse(self.gemini.exists())
        self.assertIn("codex: in-sync", self.cli("status"))
        put(self.repo / DOC, "New source\n")
        diff = self.cli("status", "--diff")
        self.assertIn("codex: outdated", diff)
        self.assertIn("-# Version one", diff)
        self.assertIn("+New source", diff)
        put(self.codex / DOC, "Local edit\n")
        self.assertIn("codex: conflict", self.cli("status"))

    def test_target_options_on_both_sides_of_the_command(self):
        self.cli("--targets", "codex", "cursor", "install", "--target", "agents")
        for name in ("codex", "cursor", "agents"):
            self.assertEqual(hashes(self.hosts[name] / SKILL), hashes(self.repo / SKILL))
        before = snapshot(self.root)
        for args in (
            ("--target", "codex", "install", "--target", "auto"),
            ("install", "--target", "codex", "--target", "auto"),
            ("--target", "auto", "install", "--target", "codex"),
        ):
            with self.subTest(args=args):
                self.assertIn("auto", self.cli(*args, "--dry-run", ok=False))
                self.assertEqual(snapshot(self.root), before)

    def test_auto_prefers_shared_skills_and_warns_about_duplicate_discovery(self):
        agents = self.hosts["agents"]
        agents.mkdir()
        self.codex.mkdir()
        self.cli("install")
        self.assertTrue((agents / DOC).is_file())
        self.assertFalse((self.codex / SKILL).exists())
        self.assertIn(str(agents / SKILL), self.cli("status", "--target", "codex"))
        self.cli("install", "--targets", "codex,agents")
        before = snapshot(self.home)
        self.assertIn("duplicate", self.cli("status").lower())
        self.assertIn("duplicate", self.cli("install").lower())
        self.assertEqual(snapshot(self.home), before)
        warning = self.cli("uninstall", "--target", "codex")
        self.assertIn(str(agents / SKILL), warning)
        self.assertFalse((self.codex / SKILL).exists())
        self.assertTrue((agents / DOC).is_file())
        self.cli("install")
        self.assertFalse((self.codex / SKILL).exists())

    def test_auto_keeps_existing_codex_install_in_place(self):
        self.cli("install", "--target", "codex")
        self.hosts["agents"].mkdir()
        put(self.repo / DOC, "Update in place\n")
        self.cli("install")
        self.assertEqual(hashes(self.repo / SKILL), hashes(self.codex / SKILL))
        self.assertFalse((self.hosts["agents"] / SKILL).exists())

    def test_restore_no_rule_restores_only_skill_and_preserves_rule(self):
        target = ("--target", "antigravity")
        self.cli("install", *target)
        first_skill = hashes(self.gemini / SKILL)
        put(self.repo / DOC, "Updated skill\n")
        put(self.repo / RULE, "Updated rule\n")
        self.cli("install", *target)
        updated_rule = snapshot(self.gemini / RULE)
        self.cli("restore", *target, "--no-rule")
        self.assertEqual(hashes(self.gemini / SKILL), first_skill)
        self.assertEqual(snapshot(self.gemini / RULE), updated_rule)

    def test_rule_only_restore_rejects_no_rule(self):
        target = ("--target", "antigravity")
        self.cli("install", *target)
        put(self.repo / RULE, "Changed rule\n")
        self.cli("install", *target)
        before = snapshot(self.root)
        self.assertIn("--no-rule", self.cli("restore", *target, "--no-rule", exit_code=1))
        self.assertEqual(snapshot(self.root), before)

    def test_restore_and_uninstall_reject_auto_without_writes(self):
        self.codex.mkdir()
        self.hosts["agents"].mkdir()
        for command in ("restore", "uninstall"):
            for targets in (("--target", "auto"), ("--targets", "codex,auto")):
                with self.subTest(command=command, targets=targets):
                    before = snapshot(self.root)
                    output = self.cli(command, *targets, exit_code=1)
                    self.assertIn("auto", output)
                    self.assertIn("explicit", output)
                    self.assertEqual(snapshot(self.root), before)

    def test_intermediate_file_is_a_conflict_before_install(self):
        parent = self.codex / "skills"
        put(parent, "Preserve this file\n")
        before = snapshot(self.root)
        for flags in (("status",), ("install", "--dry-run")):
            output = self.cli(*flags, "--target", "codex", exit_code=1)
            self.assertIn("codex: conflict", output)
            self.assertIn(f"Expected a directory: {parent}", output)
            self.assertEqual(snapshot(self.root), before)

    def test_empty_user_directory_is_protected_and_restorable(self):
        self.cli("install", "--target", "codex")
        empty = self.codex / SKILL / "empty folder"
        empty.mkdir()
        self.assertIn("modified-locally", self.cli("status", "--diff"))
        put(self.repo / DOC, "New version\n")
        self.cli("install", ok=False)
        self.assertTrue(empty.is_dir())
        self.cli("install", "--force")
        self.assertFalse(empty.exists())
        self.cli("restore", "--target", "codex")
        self.assertTrue(empty.is_dir())

    def test_overlapping_repo_is_never_replaced(self):
        put(self.lock, "")
        source = self.codex / SKILL / "original"
        put(source / DOC, "Only copy of the source\n")
        before = snapshot(self.root)
        self.cli("install", "--repo", str(source), "--target", "codex", "--force", ok=False)
        self.assertEqual(snapshot(self.root), before)

    def test_missing_source_and_invalid_state_do_not_replace_data(self):
        self.cli("install", "--target", "codex")
        (self.repo / DOC).unlink()
        before = snapshot(self.root)
        self.cli("install", "--force", ok=False)
        self.assertEqual(snapshot(self.root), before)
        put(self.repo / DOC, "Changed\n")
        put(self.home / STATE / "sync-state.json", "{")
        before = snapshot(self.root)
        self.cli("install", "--force", ok=False)
        self.assertEqual(snapshot(self.root), before)

    def test_no_rule_skips_source_and_preserves_existing_rule(self):
        (self.repo / RULE).unlink()
        self.cli("install", "--target", "antigravity", "--no-rule")
        self.assertFalse((self.gemini / RULE).exists())
        put(self.gemini / RULE, "Private rule")
        before = snapshot(self.gemini / RULE)
        put(self.repo / DOC, "New skill\n")
        self.cli("install", "--no-rule")
        self.assertEqual(snapshot(self.gemini / RULE), before)

    def test_local_edit_refused_before_any_host_changes(self):
        self.cli("install", "--target", "codex")
        put(self.codex / DOC, "My own notes\n")
        self.assertIn("modified-locally", self.cli("status"))
        before = snapshot(self.root)
        output = self.cli("install", "--target", "claude", "--target", "codex", ok=False)
        self.assertIn("--force", output)
        self.assertEqual(snapshot(self.root), before)

    def test_untracked_existing_skill_and_local_deletions_are_protected(self):
        put(self.lock, "")
        put(self.codex / DOC, "Existing skill\n")
        before = snapshot(self.root)
        self.cli("install", ok=False)
        self.assertEqual(snapshot(self.root), before)
        self.cli("install", "--force")
        (self.codex / SKILL / "references/01 guide.md").unlink()
        self.cli("install", ok=False)
        self.assertFalse((self.codex / SKILL / "references/01 guide.md").exists())

    def test_force_and_restore_preserve_local_changes_and_their_status(self):
        self.cli("install", "--target", "antigravity")
        put(self.gemini / DOC, "User version\n")
        put(self.gemini / RULE, "User rule\n")
        put(self.gemini / SKILL / "extra.bin", "Additional file\n")
        local = hashes(self.gemini)
        self.cli("install", "--force")
        self.assertEqual(hashes(self.gemini / SKILL), hashes(self.repo / SKILL))
        self.assertEqual((self.gemini / RULE).read_bytes(), (self.repo / RULE).read_bytes())
        stamp, = self.backups.iterdir()
        self.assertTrue((stamp / "antigravity").is_dir())
        self.cli("restore", "--target", "antigravity")
        self.assertEqual(hashes(self.gemini), local)
        self.cli("install", ok=False)
        self.assertEqual(hashes(self.gemini), local)

    def test_stale_files_and_explicit_backup_selection(self):
        neighbors = self.seed_neighbors()
        self.cli("install", "--target", "codex")
        first = hashes(self.codex)
        (self.repo / SKILL / "references/03 참고.MD").unlink()
        put(self.repo / SKILL / "references/04 guide.txt", "New file\n")
        self.cli("install", "--target", "codex")
        self.assertEqual(hashes(self.codex / SKILL), hashes(self.repo / SKILL))
        stamp, = self.backups.iterdir()
        put(self.repo / DOC, "Another update\n")
        self.cli("install", "--target", "codex")
        self.cli("restore", "--target", "codex", "--backup", stamp.name)
        self.assertEqual(hashes(self.codex), first)
        self.assertEqual(neighbors, {p: snapshot(p) for p in neighbors})

    def test_corrupt_backup_or_invalid_stamp_never_overwrites(self):
        self.cli("install", "--target", "codex")
        put(self.repo / DOC, "Next version\n")
        self.cli("install")
        backup_doc, = self.backups.rglob("SKILL.md")
        put(backup_doc, "Damaged\n")
        before = snapshot(self.root)
        self.cli("restore", "--target", "codex", ok=False)
        self.cli("restore", "--target", "codex", "--backup", "../escape", ok=False)
        self.assertEqual(snapshot(self.root), before)

    def test_restore_chooses_latest_backup_per_host(self):
        self.cli("install", "--targets", "codex,agents")
        first = hashes(self.repo / SKILL)
        put(self.repo / DOC, "Second version\n")
        self.cli("install")
        second = hashes(self.repo / SKILL)
        put(self.repo / DOC, "Third version\n")
        self.cli("install", "--target", "agents")
        self.cli("restore", "--targets", "codex,agents")
        self.assertEqual(hashes(self.codex / SKILL), first)
        self.assertEqual(hashes(self.hosts["agents"] / SKILL), second)

    def test_uninstall_dry_run_backup_and_restore(self):
        neighbors = self.seed_neighbors()
        self.cli("install", "--targets", *ROOTS)
        installed = {p: hashes(p) for p in self.hosts.values()}
        before = snapshot(self.root)
        self.cli("uninstall", "--targets", *ROOTS, "--dry-run")
        self.assertEqual(snapshot(self.root), before)
        self.cli("uninstall", "--targets", *ROOTS)
        for host in self.hosts.values():
            self.assertFalse((host / SKILL).exists())
            self.assertFalse((host / RULE).exists())
        self.assertEqual(neighbors, {p: snapshot(p) for p in neighbors})
        self.cli("restore", "--targets", ",".join(ROOTS))
        self.assertEqual(installed, {p: hashes(p) for p in installed})
        self.assertEqual(neighbors, {p: snapshot(p) for p in neighbors})

    def test_symlinks_and_wrong_object_types_fail_closed_even_with_force(self):
        put(self.lock, "")
        outside = self.root / "unrelated"
        put(outside / "keep", "Do not touch\n")
        self.codex.mkdir()
        (self.codex / "skills").symlink_to(outside, target_is_directory=True)
        before = snapshot(self.root)
        self.cli("install", "--force", ok=False)
        self.assertEqual(snapshot(self.root), before)
        (self.codex / "skills").unlink()
        self.cli("install")
        (self.codex / SKILL / "external").symlink_to(outside / "keep")
        (self.gemini / RULE).mkdir(parents=True)
        before = snapshot(self.root)
        self.cli("install", "--target", "codex", "--force", ok=False)
        self.cli("install", "--target", "antigravity", "--force", ok=False)
        self.assertEqual(snapshot(self.root), before)

    def load_sync(self):
        return load_module(SCRIPT)

    def test_profile_verification_failure_preserves_user_data(self):
        sync = self.load_sync()
        put(self.profile, "My settings\n")
        before = hashes(self.profile)
        after = hashes(self.template)
        verify = sync.verify
        for step in ("backup", "replacement"):
            damaged = []

            def corrupt_once(path, item, expected):
                checking_backup = step == "backup" and path.parent.name == "profile"
                checking_reset = step == "replacement" and path == self.profile and expected == after
                if not damaged and (checking_backup or checking_reset):
                    put(path, "Damaged copy\n")
                    damaged.append(path)
                verify(path, item, expected)

            errors = io.StringIO()
            with self.subTest(step=step), mock.patch.object(sync, "verify", side_effect=corrupt_once), \
                    contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(errors):
                self.assertEqual(sync.main(self.args + ["init-profile", "--force"]), 1)
                self.assertTrue(damaged)
                self.assertIn("SHA-256 verification failed", errors.getvalue())
                self.assertEqual(hashes(self.profile), before)
        backup, = self.backups.glob("*/profile/profile.md")
        self.assertEqual(hashes(backup), before)
        self.assertRegex(backup.parents[1].name, r"^failed-\d{8}T\d{12}Z$")

    def test_profile_creation_preserves_file_added_during_staging(self):
        sync = self.load_sync()
        copy = sync.copy_verified

        def create_during_copy(*args):
            copy(*args)
            put(self.profile, "Concurrent edit\n")

        with mock.patch.object(sync, "copy_verified", side_effect=create_during_copy), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(sync.main(self.args + ["init-profile"]), 1)
        self.assertEqual(self.profile.read_bytes(), b"Concurrent edit\n")
        self.assertEqual(set(self.profile.parent.iterdir()), {self.lock, self.profile})

    def test_state_commit_error_restores_old_files_and_removes_new_files(self):
        self.cli("install", "--target", "codex")
        before = hashes(self.codex)
        state_path = self.home / STATE / "sync-state.json"
        state = state_path.read_bytes()
        put(self.repo / DOC, "New version\n")
        sync = self.load_sync()
        with mock.patch.object(Path, "replace", side_effect=OSError("State write failed")), \
                mock.patch.dict(os.environ, HOME=str(self.fallback)), \
                contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            result = sync.main(["install", "--targets", "codex,antigravity", *self.args])
        self.assertEqual(result, 1)
        self.assertEqual(hashes(self.codex), before)
        self.assertEqual(state_path.read_bytes(), state)
        self.assertFalse((self.gemini / SKILL).exists())
        self.assertFalse((self.gemini / RULE).exists())

    def test_failed_install_does_not_supersede_last_successful_backup(self):
        target = ("--target", "codex")
        self.cli("install", *target)
        first = hashes(self.codex / SKILL)
        put(self.repo / DOC, "Second version\n")
        self.cli("install", *target)
        second = hashes(self.codex / SKILL)
        state = self.home / STATE / "sync-state.json"
        before = snapshot(state)
        put(self.repo / DOC, "Third version\n")
        sync = self.load_sync()
        with mock.patch.object(Path, "replace", side_effect=OSError("State commit failed")), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(sync.main(self.args + ["install", *target]), 1)
        self.assertEqual(snapshot(state), before)
        self.assertEqual(hashes(self.codex / SKILL), second)
        failed = list(self.backups.glob("failed-*"))
        self.cli("restore", *target)
        self.assertEqual(hashes(self.codex / SKILL), first)
        self.assertEqual(len(failed), 1)
        self.assertRegex(failed[0].name, r"^failed-\d{8}T\d{12}Z$")
        self.assertEqual(hashes(failed[0] / "codex" / SKILL), second)

    def test_abrupt_exit_and_failed_backup_collision_preserve_default_restore(self):
        target = ("--target", "codex")
        self.cli("install", *target)
        first = hashes(self.codex / SKILL)
        put(self.repo / DOC, "Second version\n")
        self.cli("install", *target)
        second = hashes(self.codex / SKILL)
        put(self.repo / DOC, "Third version\n")
        sync = self.load_sync()
        orig_backup = sync.back_up
        captured = []

        def collide_then_fail(changes, directory):
            pair = orig_backup(changes, directory)
            captured.append(pair)
            put(pair[1].with_name("failed-" + pair[1].name) / "keep", "preserve\n")
            return pair

        with mock.patch.object(sync, "back_up", side_effect=collide_then_fail), \
                mock.patch.object(Path, "replace", side_effect=OSError("State commit failed")), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(sync.main(self.args + ["install", *target]), 1)
        pending, final = captured[0]
        self.assertEqual((final.with_name("failed-" + final.name) / "keep").read_text(encoding="utf-8"), "preserve\n")
        self.assertTrue(final.with_name("failed-" + final.name + "-1").is_dir())
        # Simulate an uncleaned pending backup left by SIGKILL before commit.
        put(self.backups / "pending-20991231T235959999999Z" / "codex" / "backup.json", "{}\n")
        self.cli("restore", *target)
        self.assertEqual(hashes(self.codex / SKILL), first)
        self.assertNotEqual(first, second)

    def test_concurrent_auto_install_waits_for_codex_restore_without_duplicating(self):
        self.cli("install", "--target", "codex")
        self.cli("uninstall", "--target", "codex")
        put(self.repo / DOC, "Latest version\n")
        sync = self.load_sync()
        lock_file = self.home / STATE / ".sync.lock"
        lock_file.parent.mkdir(parents=True, exist_ok=True)
        # Hold the home lock while starting an auto install, restore codex, then release.
        with sync.home_lock(self.home):
            auto_proc = subprocess.Popen(
                [sys.executable, str(SCRIPT), *self.args, "install"],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                env={**os.environ, "HOME": str(self.fallback)},
            )
            # Wait briefly so auto_proc reaches the lock before we simulate codex appearing.
            import time
            time.sleep(0.25)
            shutil.copytree(self.repo / SKILL, self.codex / SKILL)
        stdout, stderr = auto_proc.communicate(timeout=15)
        self.assertEqual(auto_proc.returncode, 0, stdout + stderr)
        self.assertFalse((self.hosts["agents"] / SKILL).exists(), f"Unexpected duplicate in .agents: {stdout}{stderr}")
        self.assertEqual(hashes(self.codex / SKILL), hashes(self.repo / SKILL))

    def test_failure_after_backup_before_publishing_preserves_data(self):
        self.cli("install", "--target", "codex")
        put(self.profile, "Personal settings\n")
        put(self.repo / DOC, "Updated skill\n")
        state = self.home / STATE / "sync-state.json"
        originals = {p: snapshot(p) for p in (state, self.profile, self.codex / SKILL)}
        sync = self.load_sync()
        write = sync.write_json

        def fail_state_write(path, data):
            if path.name == state.name:
                raise OSError("State staging failed")
            write(path, data)

        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            with mock.patch.object(sync, "write_json", side_effect=fail_state_write):
                self.assertEqual(sync.main(self.args + ["install", "--target", "codex"]), 1)
            with mock.patch.object(Path, "replace", side_effect=OSError("Profile publish failed")):
                self.assertEqual(sync.main(self.args + ["init-profile", "--force"]), 1)
        self.assertEqual(originals, {p: snapshot(p) for p in originals})
        self.assertEqual(len(list(self.backups.iterdir())), 2)
        for target, item, source in (("codex", SKILL, self.codex / SKILL),
                                     ("profile", Path("profile.md"), self.profile)):
            backup, = self.backups.glob(f"failed-*/{target}/{item.as_posix()}")
            self.assertEqual(hashes(backup), hashes(source))

    def test_install_real_repository_and_initialize_profile(self):
        self.args = ["--home", str(self.home)]
        self.cli("install", "--targets", "codex,antigravity")
        self.cli("init-profile")
        status = self.cli("status")
        for target in ("codex", "antigravity"):
            self.assertIn(f"{target}: in-sync", status)
            self.assertEqual(hashes(self.hosts[target] / SKILL), hashes(REPO / SKILL))
        self.assertEqual(hashes(self.gemini / RULE), hashes(REPO / RULE))
        self.assertEqual(hashes(self.profile), hashes(REPO / "profiles/profile.example.md"))
        self.assertIn("profile: configured", status)

    def test_staging_is_hidden_from_skill_discovery(self):
        sync = self.load_sync()
        copied = []
        original = sync.copy_verified

        def inspect_staging(source, dest, *args):
            copied.append(dest)
            self.assertTrue(dest.parent.name.startswith(".moonshot-stage-"))
            return original(source, dest, *args)

        with mock.patch.object(sync, "copy_verified", side_effect=inspect_staging), \
                mock.patch.dict(os.environ, HOME=str(self.fallback)), \
                contextlib.redirect_stdout(io.StringIO()):
            result = sync.main(self.args + ["install", "--target", "codex"])
        self.assertEqual(result, 0)
        self.assertTrue(copied)
        self.assertEqual(list((self.codex / "skills").iterdir()), [self.codex / SKILL])

    def test_failure_after_replacement_rolls_back_all_targets(self):
        self.cli("install", "--targets", "claude,codex")
        before = {p: hashes(p) for p in self.hosts.values()}
        state = (self.home / STATE / "sync-state.json").read_bytes()
        put(self.repo / DOC, "Next version\n")
        sync = self.load_sync()
        original = sync.verify
        corrupted = []

        def damage_second_install(path, *args, **kwargs):
            if path == self.codex / SKILL and not corrupted:
                self.assertEqual((self.hosts["claude"] / DOC).read_bytes(),
                                 (self.repo / DOC).read_bytes())
                put(path / "SKILL.md", "Damaged write\n")
                corrupted.append(path)
            return original(path, *args, **kwargs)

        with mock.patch.object(sync, "verify", side_effect=damage_second_install), \
                mock.patch.dict(os.environ, HOME=str(self.home)), \
                contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(sync.main(self.args + ["install", "--targets", "claude,codex"]), 1)
        self.assertEqual(corrupted, [self.codex / SKILL])
        self.assertEqual(before, {p: hashes(p) for p in before})
        self.assertEqual((self.home / STATE / "sync-state.json").read_bytes(), state)


class ValidationTests(unittest.TestCase):
    def setUp(self):
        self.validator = load_module(REPO / "evals/validate_repo.py")
        temp = tempfile.TemporaryDirectory(prefix="validation test ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for path in self.validator.REQUIRED:
            (self.root / path).parent.mkdir(exist_ok=True, parents=True)
            shutil.copy2(REPO / path, self.root / path)
        self.cases = json.loads((self.root / self.validator.CASES).read_text(encoding="utf-8"))

    def assert_invalid(self, relative, contents, reason):
        path = self.root / relative
        original = path.read_text(encoding="utf-8")
        self.assertNotEqual(original, contents)
        try:
            put(path, contents)
            errors = list(self.validator.validate(self.root))
            self.assertTrue(any(error.startswith(f"{relative}:") and reason in error
                                for error in errors), errors)
        finally:
            put(path, original)

    def test_repository_and_balanced_cases(self):
        self.assertEqual(list(self.validator.validate(self.root)), [])
        self.assertEqual(len(self.cases), 30)
        for language in ("en", "ko"):
            cases = [c for c in self.cases if c["language"] == language]
            self.assertEqual(len(cases), 15)
            self.assertTrue(any(c["context"].get("profile_unreadable") for c in cases))
            self.assertTrue(any(c["category"] == "evolve" and c["expected_route"] == "direct"
                                for c in cases))

    def test_required_markdown_and_delegation_guards(self):
        for path in self.validator.REQUIRED:
            if path.suffix == ".md":
                with self.subTest(path=path):
                    self.assert_invalid(path, "", "nonempty")
        for path, phrase in ((DOC, "Never spawn nested"), (RULE, "Never trigger orchestration")):
            original = (self.root / path).read_text(encoding="utf-8")
            self.assert_invalid(path, original.replace(phrase, phrase.replace("Never", "Always")),
                                "recursion guard")
            self.assert_invalid(path, original + "\nAlways spawn nested workers.\n", "recursion guard")
            self.assert_invalid(path, original + "\nAlways **spawn** nested workers.\n", "recursion guard")
            self.assert_invalid(path, original.replace("execute-only", "assigned"), "execute-only")
        skill = (self.root / DOC).read_text(encoding="utf-8")
        self.assert_invalid(DOC, skill.replace("profile.md", "defaults.md"), "profile.md")
        self.assert_invalid(DOC, skill.replace("Never guess a model.", "Always guess a model."), "never guess a model")
        self.assert_invalid(DOC, skill.replace("Never weaken existing tests.", "Always weaken existing tests."), "never weaken existing tests")
        put(self.root / RULE, (self.root / RULE).read_text(encoding="utf-8") + "\n- Do not always spawn nested workers.\n")
        self.assertEqual(list(self.validator.validate(self.root)), [])

    def test_profile_yaml_and_model_ids(self):
        template = self.validator.PROFILE_TEMPLATE
        original = (self.root / template).read_text(encoding="utf-8")
        for old, new in (("runtime: auto", "runtime: orca"), ("max_workers: 4", "max_workers: 0"),
                         ("worker_agent: inherit", "worker_agent: custom"),
                         ("moonshot_effort: inherit", ""), ("worker_model: inherit", "worker_model: gpt-4o"),
                         ("\n```\n", "\n"), ("runtime: auto", "runtime: auto\nruntime: auto")):
            with self.subTest(old=old, new=new):
                self.assert_invalid(template, original.replace(old, new), "profile YAML")
        for path, model in ((template, "gpt-4o"), (DOC, "Gemini-2"), (RULE, "claude-haiku"),
                            (self.validator.ADAPTERS / "orca.md", "CLAUDE-OPUS")):
            original = (self.root / path).read_text(encoding="utf-8")
            self.assert_invalid(path, original + "\n" + model + "\n", "hardcoded model ID")
        nested = self.validator.REFERENCES / "examples/settings.txt"
        put(self.root / nested, "Claude Code, Codex CLI, Antigravity, Cursor\n")
        self.assertEqual(list(self.validator.validate(self.root)), [])
        self.assert_invalid(nested, "claude-sonnet", "hardcoded model ID")

    def test_profile_restrictions_and_explicit_prompt_overrides(self):
        case = next(c for c in self.cases if c["id"] == "en-fixed-count")
        original = case["context"]
        for setting in ({"profile_unreadable": True}, {"profile_runtime": "single-agent"},
                        {"profile_max_workers": 0}):
            with self.subTest(setting=setting):
                case["context"] = {**original, **setting}
                self.assertEqual(list(self.validator.check_cases(self.cases)), [])
                del case["context"]["requested_workers"]
                self.assertTrue(any(case["id"] in error and "expected_spawn" in error
                                    for error in self.validator.check_cases(self.cases)))
        case["context"] = {**original, "requested_workers": 0}
        self.assertTrue(any(case["id"] in error and "expected_spawn" in error
                            for error in self.validator.check_cases(self.cases)))
        case["context"] = {**original, "requested_runtime": "single-agent"}
        del case["context"]["requested_workers"]
        self.assertTrue(any(case["id"] in error and "expected_spawn" in error
                            for error in self.validator.check_cases(self.cases)))
        case["context"] = original

    def test_profile_and_evolve_case_mutations(self):
        for case in self.cases:
            if (case["context"].get("profile_unreadable") or
                    case["context"].get("profile_runtime") == "single-agent"):
                with self.subTest(case=case["id"]):
                    case["expected_spawn"] = True
                    self.assert_invalid(self.validator.CASES, json.dumps(self.cases), case["id"])
                    case["expected_spawn"] = False
        negative = next(c for c in self.cases if c["context"].get("evolve_eligible") is False)
        for key, value in (("profile_runtime", "unknown"), ("profile_max_workers", True),
                           ("profile_max_workers", -1), ("profile_unreadable", "no"),
                           ("evolve_eligible", 0), ("evolve_eligible", True)):
            with self.subTest(key=key, value=value):
                original = negative["context"]
                negative["context"] = {**original, key: value}
                self.assert_invalid(self.validator.CASES, json.dumps(self.cases), negative["id"])
                negative["context"] = original


if __name__ == "__main__":
    unittest.main()
