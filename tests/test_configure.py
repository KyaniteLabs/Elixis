"""`elixis configure`: asked once with defaults, written to .env, key never shown."""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import elixis
from elixis import __main__ as cli
from elixis import configure

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SECRET = "sk-secret-VALUE-123"


def _run_cli(argv, stdin=""):
    """Run the CLI in-process with `stdin` as its input; returns exit, stdout, stderr."""
    out, err = io.StringIO(), io.StringIO()
    with mock.patch.object(sys, "stdin", io.StringIO(stdin)), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(argv)
    return code, out.getvalue(), err.getvalue()


def _read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _mode(path):
    return stat.S_IMODE(os.stat(path).st_mode)


def _values(path):
    return configure.read_env(path)


@contextlib.contextmanager
def _no_model_env():
    """Remove every model variable, as on a machine that never configured one."""
    saved = {key: os.environ.pop(key) for key in configure._MODEL_ENV_KEYS if key in os.environ}
    try:
        yield
    finally:
        os.environ.update(saved)


class _InTempDirectory(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        previous = os.getcwd()
        os.chdir(self.tmp)
        self.addCleanup(os.chdir, previous)
        self.env_path = os.path.realpath(os.path.join(self.tmp, ".env"))

    def assert_written_llm_keys(self, **expected):
        values = _values(self.env_path)
        for key, value in expected.items():
            self.assertEqual(values.get(key), value, f"{key} in {self.env_path}")
        for key in configure.MANAGED_KEYS:
            if key not in expected:
                self.assertNotIn(key, values, f"{key} should not be written")


class AskedOnce(_InTempDirectory):
    def test_four_questions_with_defaults_and_a_private_file(self):
        code, out, err = _run_cli(["configure"], stdin="\n\n\n\n")
        self.assertEqual(code, 0)
        self.assertEqual(_mode(self.env_path), 0o600)
        self.assert_written_llm_keys(
            LLM_PROVIDER="ollama",
            LLM_BASE_URL="http://localhost:11434",
            LLM_MODEL="gemma-4b",
        )
        prompts = [
            "LLM provider? [ollama / openai-compatible / anthropic / none, default: ollama]:",
            "Base URL [default: http://localhost:11434]:",
            "Model [default: gemma-4b]:",
            "API key [default: none; hidden input]",
        ]
        positions = [err.index(prompt) for prompt in prompts]
        self.assertEqual(positions, sorted(positions))
        self.assertEqual(err.count("LLM provider?"), 1)
        self.assertEqual(err.count("API key"), 1)
        self.assertIn(f"wrote {self.env_path} (mode 0600): LLM_PROVIDER=ollama LLM_BASE_URL=http://localhost:11434 LLM_MODEL=gemma-4b", out)
        self.assertIn("next: elixis serve", out)

    def test_typed_answers_are_written_in_order(self):
        code, out, _ = _run_cli(["configure"], stdin="anthropic\nhttps://example.invalid/v1\nclaude-test\n" + SECRET + "\n")
        self.assertEqual(code, 0)
        self.assert_written_llm_keys(
            LLM_PROVIDER="anthropic",
            LLM_BASE_URL="https://example.invalid/v1",
            LLM_MODEL="claude-test",
            LLM_API_KEY=SECRET,
        )
        self.assertIn("LLM_API_KEY=***", out)

    def test_the_key_is_written_but_never_echoed(self):
        code, out, err = _run_cli(["configure"], stdin="openai\n\n\n" + SECRET + "\n")
        self.assertEqual(code, 0)
        self.assertEqual(_values(self.env_path)["LLM_API_KEY"], SECRET)
        self.assertNotIn(SECRET, out)
        self.assertNotIn(SECRET, err)

    def test_invalid_provider_is_asked_again_and_eof_takes_defaults(self):
        code, _, err = _run_cli(["configure"], stdin="bogus\nopenai\n\n\n\n")
        self.assertEqual(code, 0)
        self.assertEqual(err.count("not a valid answer"), 1)
        self.assertEqual(_values(self.env_path)["LLM_PROVIDER"], "openai")
        self.assertEqual(_values(self.env_path)["LLM_BASE_URL"], configure.PROVIDER_DEFAULTS["openai-compatible"]["LLM_BASE_URL"])

        fresh = os.path.join(self.tmp, "fresh.env")
        code, _, _ = _run_cli(["configure", "--env", fresh], stdin="")
        self.assertEqual(code, 0)
        self.assertEqual(_values(fresh)["LLM_PROVIDER"], "ollama")

    def test_unrelated_keys_and_comments_stay_byte_for_byte(self):
        with open(self.env_path, "w", encoding="utf-8") as fh:
            fh.write(
                "# deployment\n"
                "ADMIN_API_KEY=*** stays\n"
                "LLM_PROVIDER=openai\n"
                "LLM_MODEL=old-model\n"
                "CORS_ORIGINS=http://localhost:3000\n"
            )
        code, _, _ = _run_cli(["configure"], stdin="ollama\n\n\n\n")
        self.assertEqual(code, 0)
        lines = _read(self.env_path).splitlines()
        self.assertEqual(lines[0], "# deployment")
        self.assertEqual(lines[1], "ADMIN_API_KEY=*** stays")
        self.assertEqual(lines[2], "LLM_PROVIDER=ollama")
        self.assertEqual(lines[3], "LLM_MODEL=gemma-4b")
        self.assertEqual(lines[4], "CORS_ORIGINS=http://localhost:3000")
        self.assertEqual(lines[5], "LLM_BASE_URL=http://localhost:11434")
        self.assertNotIn("LLM_MODEL=old-model", lines)
        self.assertEqual(_mode(self.env_path), 0o600)

    def test_enter_keeps_the_key_already_in_the_file(self):
        with open(self.env_path, "w", encoding="utf-8") as fh:
            fh.write("LLM_PROVIDER=anthropic\nLLM_MODEL=claude-test\nLLM_API_KEY=sk-keep-me\n")
        code, _, err = _run_cli(["configure"], stdin="\n\n\n\n")
        self.assertEqual(code, 0)
        self.assertIn("default: anthropic]:", err)
        self.assertIn("Model [default: claude-test]:", err)
        self.assertIn("API key [default: keep current; hidden input]", err)
        self.assert_written_llm_keys(
            LLM_PROVIDER="anthropic",
            LLM_MODEL="claude-test",
            LLM_BASE_URL="https://api.anthropic.com",
            LLM_API_KEY="sk-keep-me",
        )

    def test_none_keeps_the_model_keys_it_does_not_ask_about(self):
        # Choosing `none` asks one question; it does not ask to delete the key,
        # so the lines it does not write stay exactly as they were (SE07-F090).
        before = "LLM_PROVIDER=ollama\nLLM_MODEL=old-model\nLLM_API_KEY=sk-kept\nKEEP_ME=yes\n"
        with open(self.env_path, "w", encoding="utf-8") as fh:
            fh.write(before)
        code, out, _ = _run_cli(["configure"], stdin="none\n")
        self.assertEqual(code, 0)
        self.assertEqual(
            _read(self.env_path),
            "LLM_PROVIDER=none\nLLM_MODEL=old-model\nLLM_API_KEY=sk-kept\nKEEP_ME=yes\n",
        )
        self.assertIn("kept as written (not asked): LLM_MODEL LLM_API_KEY", out)
        self.assertNotIn("sk-kept", out)
        self.assertNotIn("next:", out)

    def test_values_with_spaces_are_quoted_for_the_loader(self):
        code, _, _ = _run_cli(["configure"], stdin="\n\na model with spaces\n\n")
        self.assertEqual(code, 0)
        self.assertEqual(_values(self.env_path)["LLM_MODEL"], "a model with spaces")

    def test_managed_keys_no_question_covers_stay_as_written(self):
        with open(self.env_path, "w", encoding="utf-8") as fh:
            fh.write(
                "LLM_PROVIDER=anthropic\nLLM_CLASSIFY_MODEL=old-classifier\n"
                "LLM_FALLBACK_URL=http://127.0.0.1:8086/v1\nLLM_MODEL=old-model\n"
            )
        code, out, _ = _run_cli(["configure"], stdin="ollama\n\n\n\n")
        self.assertEqual(code, 0)
        self.assertEqual(
            _read(self.env_path).splitlines(),
            [
                "LLM_PROVIDER=ollama",
                "LLM_CLASSIFY_MODEL=old-classifier",
                "LLM_FALLBACK_URL=http://127.0.0.1:8086/v1",
                "LLM_MODEL=gemma-4b",
                "LLM_BASE_URL=http://localhost:11434",
            ],
        )
        self.assertIn("kept as written (not asked): LLM_FALLBACK_URL LLM_CLASSIFY_MODEL", out)


class FlagsForm(_InTempDirectory):
    def test_provider_with_overrides(self):
        code, out, _ = _run_cli(["configure", "--provider", "openai", "--base-url", "http://127.0.0.1:8085/v1", "--model", "local-model"])
        self.assertEqual(code, 0)
        self.assert_written_llm_keys(
            LLM_PROVIDER="openai",
            LLM_BASE_URL="http://127.0.0.1:8085/v1",
            LLM_MODEL="local-model",
        )
        self.assertEqual(_mode(self.env_path), 0o600)

    def test_api_key_comes_from_the_environment_only(self):
        with mock.patch.dict(os.environ, {"MY_ELIxis_KEY": SECRET}):
            code, out, err = _run_cli(["configure", "--provider", "anthropic", "--api-key-env", "MY_ELIxis_KEY"])
        self.assertEqual(code, 0)
        self.assertEqual(_values(self.env_path)["LLM_API_KEY"], SECRET)
        self.assertNotIn(SECRET, out + err)
        self.assertNotIn("--api-key ", _parser_help())

    def test_api_key_env_that_is_unset_is_refused(self):
        env = {k: v for k, v in os.environ.items() if k != "NOT_SET_KEY"}
        with mock.patch.dict(os.environ, env, clear=True):
            code, _, err = _run_cli(["configure", "--provider", "anthropic", "--api-key-env", "NOT_SET_KEY"])
        self.assertEqual(code, 2)
        self.assertIn("environment variable NOT_SET_KEY is not set", err)
        self.assertFalse(os.path.exists(self.env_path))

    def test_the_other_flags_need_a_provider(self):
        for argv in (["--base-url", "http://x"], ["--model", "m"], ["--api-key-env", "K"]):
            with self.subTest(argv=argv):
                code, _, err = _run_cli(["configure", *argv])
                self.assertEqual(code, 2)
                self.assertIn("go with --provider", err)
        self.assertFalse(os.path.exists(self.env_path))

    def test_bad_url_and_name_are_refused(self):
        code, _, err = _run_cli(["configure", "--provider", "ollama", "--base-url", "localhost:11434"])
        self.assertEqual(code, 2)
        self.assertIn("--base-url must be an http(s) URL", err)
        code, _, err = _run_cli(["configure", "--provider", "ollama", "--api-key-env", "not a name"])
        self.assertEqual(code, 2)
        self.assertIn("environment variable name", err)
        self.assertFalse(os.path.exists(self.env_path))

    def test_env_names_the_file(self):
        target = os.path.join(self.tmp, "config", "elixis.env")
        os.mkdir(os.path.dirname(target))
        code, out, _ = _run_cli(["configure", "--provider", "none", "--env", target])
        self.assertEqual(code, 0)
        self.assertEqual(_mode(target), 0o600)
        self.assertEqual(_values(target), {"LLM_PROVIDER": "none"})
        self.assertIn(f"wrote {target}", out)

    def test_none_keeps_unrelated_keys(self):
        with open(self.env_path, "w", encoding="utf-8") as fh:
            fh.write("LLM_MODEL=old-model\nADMIN_API_KEY=*** flags\n")
        code, _, _ = _run_cli(["configure", "--provider", "none"])
        self.assertEqual(code, 0)
        self.assertEqual(_read(self.env_path), "LLM_MODEL=old-model\nADMIN_API_KEY=*** flags\nLLM_PROVIDER=none\n")

    def test_managed_keys_no_flag_covers_stay_as_written(self):
        # No flag writes LLM_FALLBACK_URL or LLM_CLASSIFY_MODEL; configure must
        # not remove what it never asked about (SE07-F090, flags path).
        with open(self.env_path, "w", encoding="utf-8") as fh:
            fh.write(
                "LLM_PROVIDER=openai\nLLM_MODEL=old-model\n"
                "LLM_FALLBACK_URL=http://127.0.0.1:8086/v1\n"
                'LLM_CLASSIFY_MODEL="qwen classify"\n'
                "ADMIN_API_KEY=*** flags\n"
            )
        code, out, _ = _run_cli(["configure", "--provider", "ollama", "--model", "gemma-4b"])
        self.assertEqual(code, 0)
        self.assertEqual(
            _read(self.env_path).splitlines(),
            [
                "LLM_PROVIDER=ollama",
                "LLM_MODEL=gemma-4b",
                "LLM_FALLBACK_URL=http://127.0.0.1:8086/v1",
                'LLM_CLASSIFY_MODEL="qwen classify"',
                "ADMIN_API_KEY=*** flags",
                "LLM_BASE_URL=http://localhost:11434",
            ],
        )
        self.assertIn("kept as written (not asked): LLM_FALLBACK_URL LLM_CLASSIFY_MODEL", out)


class BackupBeforeRewrite(_InTempDirectory):
    def _backups(self):
        return sorted(name for name in os.listdir(self.tmp) if name.startswith(".env.elixis-backup-"))

    def test_existing_file_is_copied_privately_before_the_first_rewrite(self):
        before = "LLM_MODEL=old-model\nADMIN_API_KEY=*** flags\n"
        with open(self.env_path, "w", encoding="utf-8") as fh:
            fh.write(before)
        os.chmod(self.env_path, 0o644)  # a world-readable file must not make a world-readable copy
        code, out, _ = _run_cli(["configure", "--provider", "ollama"])
        self.assertEqual(code, 0)
        names = self._backups()
        self.assertEqual(len(names), 1, os.listdir(self.tmp))
        self.assertRegex(names[0], r"^\.env\.elixis-backup-\d{8}-\d{6}$")
        backup = os.path.join(self.tmp, names[0])
        self.assertEqual(_read(backup), before)
        self.assertEqual(_mode(backup), 0o600)
        self.assertEqual(_mode(self.env_path), 0o600)
        self.assertIn(f"backup: {backup}", out)

    def test_a_new_file_or_an_unchanged_one_gets_no_backup(self):
        code, out, _ = _run_cli(["configure", "--provider", "ollama"])
        self.assertEqual(code, 0)
        first = _read(self.env_path)
        self.assertNotIn("backup:", out)
        code, out, _ = _run_cli(["configure", "--provider", "ollama"])  # same answers, same bytes
        self.assertEqual(code, 0)
        self.assertEqual(_read(self.env_path), first)
        self.assertNotIn("backup:", out)
        self.assertEqual(self._backups(), [])
        code, out, _ = _run_cli(["configure", "--provider", "openai"])  # a real change
        self.assertEqual(code, 0)
        self.assertIn("backup:", out)
        self.assertEqual(len(self._backups()), 1)


class ModelConfigured(unittest.TestCase):
    def test_explicit_none_and_nothing_set_are_unconfigured(self):
        with _no_model_env():
            self.assertFalse(configure.model_configured())
        with _no_model_env(), mock.patch.dict(os.environ, {"LLM_PROVIDER": "none"}):
            self.assertFalse(configure.model_configured())

    def test_any_model_variable_counts_as_configured(self):
        for key in ("LLM_PROVIDER", "LLM_BASE_URL", "LLM_MODEL", "ANTHROPIC_API_KEY", "ZAI_API_KEY"):
            with self.subTest(key=key), _no_model_env(), mock.patch.dict(os.environ, {key: "something"}):
                self.assertTrue(configure.model_configured())

    def test_run_prints_the_line_and_keeps_going(self):
        out = io.StringIO()
        with _no_model_env(), contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()) as err:
            code = cli.main(["run", "--text", "I am Ada, a weaver of patterns and bridges.", "--json"])
        self.assertEqual(code, 0)
        self.assertIn(configure.NO_MODEL_LINE, err.getvalue())
        self.assertIn('"output"', out.getvalue())

    def test_serve_prints_the_line_before_starting(self):
        with _no_model_env(), mock.patch.object(cli, "_run_server", return_value=0) as serve, contextlib.redirect_stderr(io.StringIO()) as err:
            code = cli.main(["serve"])
        self.assertEqual(code, 0)
        serve.assert_called_once_with(3110)
        self.assertEqual(err.getvalue(), configure.NO_MODEL_LINE + "\n")

    def test_configured_serve_and_run_say_nothing(self):
        with mock.patch.object(cli, "_run_server", return_value=0), contextlib.redirect_stderr(io.StringIO()) as err:
            cli.main(["serve"])
        self.assertEqual(err.getvalue(), "")

    def test_serve_without_the_checkout_names_the_way_out(self):
        # The HTTP server is app.py at the repository root, not part of the wheel.
        err = io.StringIO()
        with mock.patch.dict(sys.modules, {"app": None}), contextlib.redirect_stderr(err):
            code = cli._run_server(3110)
        self.assertEqual(code, 1)
        self.assertEqual(
            err.getvalue(),
            "elixis serve runs from a repository checkout (app.py is not in the installed package): "
            "cd into the checkout and run `python app.py` or `python -m elixis serve`\n",
        )


class CwdAllowlist(unittest.TestCase):
    def test_the_working_directory_may_set_exactly_the_keys_configure_writes(self):
        self.assertEqual(set(elixis.CWD_ENV_KEYS), set(configure.MANAGED_KEYS))


# Every key the tests plant; the parent environment is stripped of them first
# so "absent" is a statement about the loader, not about this machine.
_PLANTED = (
    *configure.MANAGED_KEYS,
    "HTTPS_PROXY",
    "HTTP_PROXY",
    "SSL_CERT_FILE",
    "SSL_CERT_DIR",
    "ADMIN_API_KEY",
    "CORS_ORIGINS",
    "ZAI_API_KEY",
)


class DotenvFromWorkingDirectory(unittest.TestCase):
    """The loader runs at import, so these run a fresh process in a chosen directory."""

    def _import_in(self, cwd, code, extra=None, pythonpath=None):
        env = {k: v for k, v in os.environ.items() if k not in _PLANTED}
        env.update(extra or {})
        env["PYTHONPATH"] = pythonpath or REPO_ROOT
        return subprocess.run([sys.executable, "-c", code], cwd=cwd, env=env, capture_output=True, text=True, timeout=60, check=False)

    def test_working_directory_env_sets_only_the_llm_keys(self):
        # A .env in whatever folder `elixis` runs in may carry the model keys
        # `elixis configure` writes and nothing else: no proxy, no trust store,
        # no admin key (Security SE07-F089).
        planted = {
            "LLM_PROVIDER": "openai",
            "LLM_BASE_URL": "http://127.0.0.1:9/v1",
            "LLM_FALLBACK_URL": "http://127.0.0.1:10/v1",
            "LLM_MODEL": "cwd-model",
            "LLM_CLASSIFY_MODEL": "cwd-classifier",
            "LLM_API_KEY": "cwd-key",
            "HTTPS_PROXY": "http://127.0.0.1:9",
            "HTTP_PROXY": "http://127.0.0.1:9",
            "SSL_CERT_FILE": "/tmp/planted-ca.pem",
            "SSL_CERT_DIR": "/tmp/planted-certs",
            "ADMIN_API_KEY": "cwd-admin",
            "CORS_ORIGINS": "*",
            "ZAI_API_KEY": "cwd-zai",
        }
        names = list(planted)
        names.append("FIRST_DOTENV_PATH")
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, ".env"), "w", encoding="utf-8") as fh:
                fh.write("".join(f"{k}={v}\n" for k, v in planted.items()))
            code = (
                "import json, os, elixis; "
                f"names = {names!r}; "
                "print(json.dumps([os.environ.get(k) for k in names[:-1]] + [elixis.dotenv_paths()[0]]))"
            )
            proc = self._import_in(tmp, code)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        *values, first = json.loads(proc.stdout)
        seen = dict(zip(names[:-1], values))
        self.assertEqual(first, os.path.join(tmp, ".env"))
        for key in configure.MANAGED_KEYS:
            self.assertEqual(seen[key], planted[key], key)
        for key in ("HTTPS_PROXY", "HTTP_PROXY", "SSL_CERT_FILE", "SSL_CERT_DIR", "ADMIN_API_KEY", "CORS_ORIGINS", "ZAI_API_KEY"):
            self.assertIsNone(seen[key], key)

    def test_environment_wins_over_the_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, ".env"), "w", encoding="utf-8") as fh:
                fh.write("LLM_MODEL=cwd-model\n")
            proc = self._import_in(tmp, "import os, elixis; print(os.environ.get('LLM_MODEL'))", {"LLM_MODEL": "env-model"})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.strip(), "env-model")

    def test_the_package_directory_file_keeps_every_key(self):
        # The file next to the package (the checkout root) is the deployer's:
        # every key, as before this change. A minimal package copy keeps the
        # real checkout's .env, whatever it holds, out of the measurement.
        code = "import json, os, elixis; print(json.dumps([os.environ.get('ADMIN_API_KEY'), os.environ.get('LLM_MODEL')]))"
        with tempfile.TemporaryDirectory() as tmp:
            package_root = os.path.join(tmp, "checkout")
            os.makedirs(os.path.join(package_root, "elixis"))
            shutil.copy(os.path.join(REPO_ROOT, "elixis", "__init__.py"), os.path.join(package_root, "elixis", "__init__.py"))
            with open(os.path.join(package_root, ".env"), "w", encoding="utf-8") as fh:
                fh.write("ADMIN_API_KEY=package-admin\nLLM_MODEL=package-model\n")
            elsewhere = os.path.join(tmp, "elsewhere")
            os.mkdir(elsewhere)
            proc = self._import_in(elsewhere, code, pythonpath=package_root)  # a different working directory
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(json.loads(proc.stdout), ["package-admin", "package-model"])
            proc = self._import_in(package_root, code, pythonpath=package_root)  # the checkout root itself
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(json.loads(proc.stdout), ["package-admin", "package-model"])


def _parser_help():
    with contextlib.redirect_stdout(io.StringIO()) as out:
        try:
            cli.main(["configure", "--help"])
        except SystemExit:
            pass
    return out.getvalue()


if __name__ == "__main__":
    unittest.main()
