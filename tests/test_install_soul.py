"""`elixis install-soul`: target paths, idempotence, backups, dry-run and --run."""

from __future__ import annotations

import contextlib
import io
import json
import os
import stat
import sys
import tempfile
import unittest
from unittest import mock

from elixis import __main__ as cli
from elixis import configure, install_soul, traces

SOUL = "# The Constructed Self\n\nMade of two habits: weaving and naming.\n"
OTHER_SOUL = "# Another Self\n\nQuieter, but still weaving.\n"
OLD_RUN_ID = "20260101_000000_000000"


def _run_cli(argv, stdin=""):
    """Run the CLI in-process with `stdin` as its input; returns exit, stdout, stderr."""
    out, err = io.StringIO(), io.StringIO()
    with mock.patch.object(sys, "stdin", io.StringIO(stdin)), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(argv)
    return code, out.getvalue(), err.getvalue()


class _Terminal(io.StringIO):
    """Stdin that claims to be a terminal, so the one question is asked."""

    def isatty(self):
        return True


def _read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


@contextlib.contextmanager
def _no_model_env():
    """Remove every model variable, as on a machine that never configured one."""
    saved = {key: os.environ.pop(key) for key in configure._MODEL_ENV_KEYS if key in os.environ}
    try:
        yield
    finally:
        os.environ.update(saved)


class _Sandbox(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.home = os.path.join(self.tmp, "home")
        self.project = os.path.join(self.tmp, "project")
        os.mkdir(self.home)
        os.mkdir(self.project)
        previous_cwd = os.getcwd()
        os.chdir(self.project)
        self.addCleanup(os.chdir, previous_cwd)
        env = mock.patch.dict(os.environ, {"HOME": self.home})
        env.start()
        self.addCleanup(env.stop)
        for name, value in (
            ("_RUNS_DIR", os.path.join(self.tmp, "runs")),
            ("_TRACES_DIR", os.path.join(self.tmp, "traces")),
            ("_REQUESTS_LOG", os.path.join(self.tmp, "requests.log")),
        ):
            patcher = mock.patch.object(traces, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def store_run(self, soul=SOUL):
        traces.save_run("brain dump", [{"name": "Ada", "type": "person"}], {"threads": [], "patterns": []}, soul)
        return traces.list_run_ids()[0]

    def claude_dir(self):
        return os.path.join(self.home, ".claude")


class TargetPaths(_Sandbox):
    def test_target_path_per_agent(self):
        expected = {
            "claude-code": os.path.join(self.home, ".claude", "elixis-SOUL.md"),
            "cursor": os.path.join(self.project, ".cursorrules"),
            "windsurf": os.path.join(self.project, ".windsurfrules"),
            "openclaw": os.path.join(self.home, ".openclaw", "workspace", "SOUL.md"),
        }
        for agent, path in expected.items():
            with self.subTest(agent=agent):
                targets = install_soul.resolve_targets(agent)
                self.assertEqual(targets[0].path, path)
        kinds = [t.kind for t in install_soul.resolve_targets("claude-code")]
        self.assertEqual(kinds, ["whole", "import"])

    def test_dir_names_the_project_for_rule_files(self):
        elsewhere = os.path.join(self.tmp, "elsewhere")
        os.mkdir(elsewhere)
        for agent, name in (("cursor", ".cursorrules"), ("windsurf", ".windsurfrules")):
            with self.subTest(agent=agent):
                targets = install_soul.resolve_targets(agent, directory=elsewhere)
                self.assertEqual([t.path for t in targets], [os.path.join(elsewhere, name)])

    def test_dir_is_for_rule_files_only(self):
        run_id = self.store_run()
        code, _, err = _run_cli(["install-soul", "--agent", "claude-code", "--dir", self.tmp, "--run", run_id])
        self.assertEqual(code, 2)
        self.assertIn("--dir applies to cursor and windsurf only", err)
        self.assertFalse(os.path.exists(self.claude_dir()))

    def test_unknown_agent_and_misused_path_are_usage_errors(self):
        run_id = self.store_run()
        code, _, err = _run_cli(["install-soul", "--agent", "codex-cli", "--run", run_id])
        self.assertEqual(code, 2)
        self.assertIn("unknown agent 'codex-cli'", err)
        code, _, err = _run_cli(["install-soul", "--agent", "openclaw", "--path", "x.md", "--run", run_id])
        self.assertEqual(code, 2)
        self.assertIn("has a fixed target", err)


class WholeFileTargets(_Sandbox):
    def test_openclaw_gets_the_whole_soul_and_a_backup(self):
        soul_file = os.path.join(self.home, ".openclaw", "workspace", "SOUL.md")
        os.makedirs(os.path.dirname(soul_file))
        with open(soul_file, "w", encoding="utf-8") as fh:
            fh.write("old soul\n")
        run_id = self.store_run()
        code, out, _ = _run_cli(["install-soul", "--agent", "openclaw", "--run", run_id])
        self.assertEqual(code, 0)
        self.assertEqual(_read(soul_file), SOUL)
        backups = [n for n in os.listdir(os.path.dirname(soul_file)) if ".elixis-backup-" in n]
        self.assertEqual(len(backups), 1, backups)
        self.assertEqual(_read(os.path.join(os.path.dirname(soul_file), backups[0])), "old soul\n")
        size = len(SOUL.encode())
        backup = os.path.join(os.path.dirname(soul_file), backups[0])
        self.assertIn(f"installed: openclaw -> {soul_file} ({size} bytes, backup {backup})", out)
        self.assertIn(f"backup: {backup}", out)

    def test_path_writes_the_whole_file_under_any_label(self):
        run_id = self.store_run()
        target = os.path.join(self.tmp, "agents", "any", "SOUL.md")
        code, out, _ = _run_cli(["install-soul", "--path", target, "--run", run_id])
        self.assertEqual(code, 0)
        self.assertEqual(_read(target), SOUL)
        self.assertIn("installed: custom -> ", out)
        other = self.store_run(OTHER_SOUL)
        code, out, _ = _run_cli(["install-soul", "--agent", "my-agent", "--path", target, "--run", other])
        self.assertEqual(code, 0)
        self.assertEqual(_read(target), OTHER_SOUL)
        self.assertIn("installed: my-agent -> ", out)

    def test_second_run_changes_nothing_and_makes_no_backup(self):
        run_id = self.store_run()
        code, _, _ = _run_cli(["install-soul", "--agent", "openclaw", "--run", run_id])
        self.assertEqual(code, 0)
        code, out, _ = _run_cli(["install-soul", "--agent", "openclaw", "--run", run_id])
        self.assertEqual(code, 0)
        soul_dir = os.path.join(self.home, ".openclaw", "workspace")
        self.assertEqual(os.listdir(soul_dir), ["SOUL.md"])
        self.assertIn(f"unchanged: {os.path.join(soul_dir, 'SOUL.md')}", out)


class ClaudeCodeImport(_Sandbox):
    def test_soul_file_plus_exactly_one_import_line(self):
        claude_md = os.path.join(self.claude_dir(), "CLAUDE.md")
        os.mkdir(self.claude_dir())
        original = "# My rules\n\nBe brief.\n"
        with open(claude_md, "w", encoding="utf-8") as fh:
            fh.write(original)
        run_id = self.store_run()
        code, _, _ = _run_cli(["install-soul", "--agent", "claude-code", "--run", run_id])
        self.assertEqual(code, 0)
        soul_file = os.path.join(self.claude_dir(), "elixis-SOUL.md")
        self.assertEqual(_read(soul_file), SOUL)
        text = _read(claude_md)
        self.assertEqual(text, original + "\n" + install_soul.CLAUDE_IMPORT_LINE + "\n")
        backups = [n for n in os.listdir(self.claude_dir()) if n.startswith("CLAUDE.md.elixis-backup-")]
        self.assertEqual(len(backups), 1)
        self.assertEqual(_read(os.path.join(self.claude_dir(), backups[0])), original)

        code, out, _ = _run_cli(["install-soul", "--agent", "claude-code", "--run", run_id])
        self.assertEqual(code, 0)
        self.assertEqual(_read(claude_md), text)
        self.assertEqual(out.count("unchanged:"), 2)
        self.assertNotIn("backup:", out)

    def test_duplicate_import_lines_collapse_to_one(self):
        claude_md = os.path.join(self.claude_dir(), "CLAUDE.md")
        os.mkdir(self.claude_dir())
        line = install_soul.CLAUDE_IMPORT_LINE
        with open(claude_md, "w", encoding="utf-8") as fh:
            fh.write(f"{line}\nKeep me.\n{line}\n\n{line}\n")
        run_id = self.store_run()
        code, _, _ = _run_cli(["install-soul", "--agent", "claude-code", "--run", run_id])
        self.assertEqual(code, 0)
        text = _read(claude_md)
        self.assertEqual(text.count(line), 1)
        self.assertIn("Keep me.", text)
        self.assertTrue(text.endswith(line + "\n"))

    def test_missing_claude_md_is_created_with_the_import_line(self):
        run_id = self.store_run()
        code, _, _ = _run_cli(["install-soul", "--agent", "claude-code", "--run", run_id])
        self.assertEqual(code, 0)
        self.assertEqual(_read(os.path.join(self.claude_dir(), "CLAUDE.md")), install_soul.CLAUDE_IMPORT_LINE + "\n")


class RuleFileBlock(_Sandbox):
    def test_block_is_appended_once_then_replaced_in_place(self):
        rules = os.path.join(self.project, ".cursorrules")
        with open(rules, "w", encoding="utf-8") as fh:
            fh.write("Be terse.\n")
        run_id = self.store_run()
        code, _, _ = _run_cli(["install-soul", "--agent", "cursor", "--run", run_id])
        self.assertEqual(code, 0)
        first = _read(rules)
        self.assertTrue(first.startswith("Be terse.\n\n" + install_soul.BLOCK_START))
        self.assertIn(SOUL.strip(), first)
        self.assertTrue(first.endswith(install_soul.BLOCK_END + "\n"))

        other = self.store_run(OTHER_SOUL)
        code, out, _ = _run_cli(["install-soul", "--agent", "cursor", "--run", other])
        self.assertEqual(code, 0)
        second = _read(rules)
        self.assertTrue(second.startswith("Be terse.\n\n" + install_soul.BLOCK_START))
        self.assertEqual(second.count(install_soul.BLOCK_START), 1)
        self.assertIn(OTHER_SOUL.strip(), second)
        self.assertNotIn(SOUL.strip(), second)
        backups = sorted(n for n in os.listdir(self.project) if n.startswith(".cursorrules.elixis-backup-"))
        self.assertEqual(len(backups), 2)
        self.assertEqual(_read(os.path.join(self.project, backups[0])), "Be terse.\n")
        self.assertEqual(_read(os.path.join(self.project, backups[1])), first)

    def test_windsurf_uses_its_own_rule_file(self):
        run_id = self.store_run()
        code, _, _ = _run_cli(["install-soul", "--agent", "windsurf", "--run", run_id])
        self.assertEqual(code, 0)
        self.assertTrue(os.path.exists(os.path.join(self.project, ".windsurfrules")))
        self.assertFalse(os.path.exists(os.path.join(self.project, ".cursorrules")))


class DryRun(_Sandbox):
    def test_dry_run_prints_the_plan_and_writes_nothing(self):
        claude_md = os.path.join(self.claude_dir(), "CLAUDE.md")
        os.mkdir(self.claude_dir())
        with open(claude_md, "w", encoding="utf-8") as fh:
            fh.write("# My rules\n")
        run_id = self.store_run()
        code, out, _ = _run_cli(["install-soul", "--agent", "claude-code", "--run", run_id, "--dry-run"])
        self.assertEqual(code, 0)
        soul_file = os.path.join(self.claude_dir(), "elixis-SOUL.md")
        size = len(SOUL.encode())
        self.assertIn(f"would write: {soul_file} ({size} bytes, new file)", out)
        self.assertIn(f"would write: {claude_md} (", out)
        self.assertIn(" bytes, replaces 11 bytes)", out)
        self.assertIn("--- /dev/null", out)
        self.assertIn("+++ " + soul_file, out)
        self.assertIn("+" + install_soul.CLAUDE_IMPORT_LINE, out)
        self.assertNotIn("installed:", out)
        self.assertFalse(os.path.exists(soul_file))
        self.assertEqual(_read(claude_md), "# My rules\n")
        self.assertEqual(os.listdir(self.claude_dir()), ["CLAUDE.md"])


class OneQuestion(_Sandbox):
    def test_enter_takes_the_default_agent(self):
        run_id = self.store_run()
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(sys, "stdin", _Terminal("\n")), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["install-soul", "--run", run_id])
        self.assertEqual(code, 0)
        self.assertEqual(err.getvalue().count(install_soul.AGENT_QUESTION), 1)
        self.assertIn("default: claude-code", err.getvalue())
        self.assertTrue(os.path.exists(os.path.join(self.claude_dir(), "elixis-SOUL.md")))

    def test_a_typed_answer_picks_the_agent(self):
        run_id = self.store_run()
        with mock.patch.object(sys, "stdin", _Terminal("Cursor\n")), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code = cli.main(["install-soul", "--run", run_id])
        self.assertEqual(code, 0)
        self.assertTrue(os.path.exists(os.path.join(self.project, ".cursorrules")))
        self.assertFalse(os.path.exists(self.claude_dir()))

    def test_no_terminal_and_no_agent_is_a_usage_error(self):
        run_id = self.store_run()
        code, out, err = _run_cli(["install-soul", "--run", run_id])
        self.assertEqual(code, 2)
        self.assertIn("usage: elixis install-soul", err)
        self.assertIn("--agent is required when stdin is not a terminal", err)
        self.assertFalse(os.path.exists(self.claude_dir()))
        self.assertFalse(os.path.exists(os.path.join(self.home, ".openclaw")))


class StoredRun(_Sandbox):
    def test_run_installs_the_identity_a_run_saved(self):
        run_id = self.store_run(SOUL)
        code, _, _ = _run_cli(["install-soul", "--agent", "openclaw", "--run", run_id])
        self.assertEqual(code, 0)
        self.assertEqual(_read(os.path.join(self.home, ".openclaw", "workspace", "SOUL.md")), SOUL)

    def test_latest_installs_the_newest_run(self):
        self.store_run(SOUL)
        newest = self.store_run(OTHER_SOUL)
        self.assertEqual(traces.list_run_ids()[0], newest)
        code, _, _ = _run_cli(["install-soul", "--agent", "openclaw", "--run", "latest"])
        self.assertEqual(code, 0)
        self.assertEqual(_read(os.path.join(self.home, ".openclaw", "workspace", "SOUL.md")), OTHER_SOUL)

    def test_unknown_run_names_the_stored_ones(self):
        run_id = self.store_run()
        code, _, err = _run_cli(["install-soul", "--agent", "openclaw", "--run", OLD_RUN_ID])
        self.assertEqual(code, 1)
        self.assertIn(f"run {OLD_RUN_ID} not found; stored runs: {run_id}", err)

    def test_run_id_shape_is_enforced(self):
        self.store_run()
        for bad in ("../../etc/passwd", "latest ", "12"):
            with self.subTest(run=bad):
                code, _, err = _run_cli(["install-soul", "--agent", "openclaw", "--run", bad])
                self.assertEqual(code, 1)
                self.assertIn("run id must look like", err)

    def test_preview_only_run_is_refused(self):
        os.mkdir(traces._RUNS_DIR)
        with open(os.path.join(traces._RUNS_DIR, OLD_RUN_ID + ".json"), "w", encoding="utf-8") as fh:
            json.dump({"soulmd_preview": SOUL[:300], "soulmd_length": len(SOUL)}, fh)
        code, _, err = _run_cli(["install-soul", "--agent", "openclaw", "--run", OLD_RUN_ID])
        self.assertEqual(code, 1)
        self.assertIn("keeps only a preview", err)
        self.assertFalse(os.path.exists(os.path.join(self.home, ".openclaw")))

    def test_latest_with_no_runs_says_so(self):
        code, _, err = _run_cli(["install-soul", "--agent", "openclaw", "--run", "latest"])
        self.assertEqual(code, 1)
        self.assertIn("no stored run to install", err)

    def test_diagnostics_leave_the_stored_text_out(self):
        self.store_run(SOUL)
        runs = traces.get_recent_runs()
        self.assertEqual(len(runs), 1)
        self.assertNotIn("soulmd", runs[0])
        self.assertEqual(runs[0]["soulmd_preview"], SOUL[:300])
        self.assertEqual(traces.load_run(traces.list_run_ids()[0])["soulmd"], SOUL)


class SynthesizingNow(_Sandbox):
    def test_file_is_synthesized_and_installed(self):
        refs = os.path.join(self.tmp, "refs.txt")
        with open(refs, "w", encoding="utf-8") as fh:
            fh.write("I am Ada, a weaver of patterns and bridges. I name things.\n")
        code, _, _ = _run_cli(["install-soul", "--agent", "cursor", "--file", refs])
        self.assertEqual(code, 0)
        rules = _read(os.path.join(self.project, ".cursorrules"))
        self.assertIn(install_soul.BLOCK_START, rules)
        self.assertIn("# The Constructed Self", rules)

    def test_unconfigured_model_prints_the_one_line_and_exits(self):
        with _no_model_env():
            self.assertFalse(configure.model_configured())
            code, out, err = _run_cli(["install-soul", "--agent", "cursor", "--text", "I am Ada."])
        self.assertEqual(code, 1)
        self.assertEqual(err, configure.NO_MODEL_LINE + "\n")
        self.assertEqual(out, "")
        self.assertFalse(os.path.exists(os.path.join(self.project, ".cursorrules")))

    def test_a_soul_source_is_required(self):
        code, _, err = _run_cli(["install-soul", "--agent", "cursor"])
        self.assertEqual(code, 2)
        self.assertIn("needs a soul", err)
        code, _, err = _run_cli(["install-soul", "--agent", "cursor", "--text", "a", "--file", "b"])
        self.assertEqual(code, 2)


class Help(unittest.TestCase):
    def test_help_names_the_subcommand_and_its_options(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(["install-soul", "--help"])
        self.assertEqual(code, 0)
        text = out.getvalue()
        self.assertIn("usage: elixis install-soul", text)
        for option in ("--agent", "--run", "--text", "--file", "--dir", "--path", "--dry-run"):
            self.assertIn(option, text)

    def test_mode_is_kept_on_an_existing_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = os.path.join(tmp, "SOUL.md")
            with open(target, "w", encoding="utf-8") as fh:
                fh.write("old\n")
            os.chmod(target, 0o640)
            install_soul.install(SOUL, [install_soul.Target("x", target, "whole")], out=io.StringIO())
            self.assertEqual(stat.S_IMODE(os.stat(target).st_mode), 0o640)
            self.assertEqual(_read(target), SOUL)


if __name__ == "__main__":
    unittest.main()
