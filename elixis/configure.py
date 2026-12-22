"""`elixis configure`: ask for the model once and write it to .env.

Standard library only. The written file carries the ``LLM_*`` keys of the
product's own template (``.env.example``); every line the questions do not
cover — unrelated keys, and managed keys this run does not write — stays as it
was. Before an existing file is first rewritten a private copy is kept next to
it as ``<file>.elixis-backup-<stamp>``. The API key is read from a hidden
prompt or from an environment variable and never travels through argv or
stdout.
"""

from __future__ import annotations

import getpass
import os
import re
import sys
import time
from dataclasses import dataclass

NO_MODEL_LINE = "No model configured. Run: elixis configure"

# What the provider question accepts. `openai-compatible` is what the template
# calls an OpenAI-shaped endpoint; the file carries `LLM_PROVIDER=openai`.
PROVIDERS = ("ollama", "openai-compatible", "anthropic", "none")
_PROVIDER_ALIASES = {"openai": "openai-compatible"}

# Defaults per provider, taken from .env.example and elixis/llm.py.
PROVIDER_DEFAULTS = {
    "ollama": {
        "LLM_PROVIDER": "ollama",
        "LLM_BASE_URL": "http://localhost:11434",
        "LLM_MODEL": "gemma-4b",
    },
    "openai-compatible": {
        "LLM_PROVIDER": "openai",
        "LLM_BASE_URL": "http://llama-local:8085/v1",
        "LLM_MODEL": "Qwen3.5-0.8B-Q4_K_M.gguf",
    },
    "anthropic": {
        "LLM_PROVIDER": "anthropic",
        "LLM_BASE_URL": "https://api.anthropic.com",
        "LLM_MODEL": "claude-sonnet-4-5",
    },
    "none": {"LLM_PROVIDER": "none"},
}

# The keys this command owns in .env: the LLM_* keys of .env.example.
MANAGED_KEYS = (
    "LLM_PROVIDER",
    "LLM_BASE_URL",
    "LLM_FALLBACK_URL",
    "LLM_MODEL",
    "LLM_CLASSIFY_MODEL",
    "LLM_API_KEY",
)

# A non-empty value in any of these means a model was configured at some point.
_MODEL_ENV_KEYS = (
    "LLM_PROVIDER",
    "LLM_BASE_URL",
    "LLM_MODEL",
    "LLM_API_KEY",
    "LLM_FALLBACK_URL",
    "ZAI_API_KEY",
    "KIMI_API_KEY",
    "MOONSHOT_API_KEY",
    "OPENROUTER_API_KEY",
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
)

_ENV_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_URL = re.compile(r"^https?://\S+$")
_NEEDS_QUOTES = re.compile(r"[\s'\"]")
_IO = dict(encoding="utf-8", errors="surrogateescape")


class ConfigureError(Exception):
    """A usage problem; the message is meant for the person at the terminal."""


@dataclass
class ConfigureResult:
    """What was written. ``values`` holds the key: show it with ``summary()``.

    ``backup`` is the private copy of the file as it was (None when nothing
    changed or the file is new); ``kept`` names the managed keys left in the
    file exactly as found because this run did not ask about them.
    """

    path: str
    values: dict
    backup: str | None = None
    kept: tuple = ()

    def summary(self) -> str:
        shown = " ".join(f"{k}={v}" for k, v in self.values.items() if k != "LLM_API_KEY")
        if "LLM_API_KEY" in self.values:
            shown += " LLM_API_KEY=***"
        lines = []
        if self.backup:
            lines.append(f"backup: {self.backup}")
        lines.append(f"wrote {self.path} (mode 0600): {shown}")
        if self.kept:
            lines.append("kept as written (not asked): " + " ".join(self.kept))
        if self.values.get("LLM_PROVIDER") != "none":
            lines.append("next: elixis serve  (http://localhost:3110)")
        return "\n".join(lines)


def model_configured() -> bool:
    """False when the configuration says there is no model.

    ``LLM_PROVIDER=none`` (what ``configure`` writes for "none") is an explicit
    no. So is a machine where nothing model-related was ever set: the built-in
    Ollama default is then a fallback, not a configuration.
    """
    if os.environ.get("LLM_PROVIDER", "").strip().lower() == "none":
        return False
    return any(os.environ.get(key, "").strip() for key in _MODEL_ENV_KEYS)


def normalize_provider(answer: str) -> str | None:
    """The provider name for an answer, or None when it is not one."""
    name = answer.strip().lower()
    name = _PROVIDER_ALIASES.get(name, name)
    return name if name in PROVIDERS else None


def read_env(path: str) -> dict:
    """The KEY=value pairs of a .env file, parsed like the import-time loader."""
    values = {}
    try:
        with open(path, **_IO) as fh:
            for raw in fh:
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                values[key.strip()] = value.strip().strip("'\"")
    except OSError:
        return {}
    return values


def provider_values(
    provider: str,
    base_url: str | None = None,
    model: str | None = None,
    api_key: str | None = None,
) -> dict:
    """The managed keys to write for one provider."""
    if provider not in PROVIDER_DEFAULTS:
        raise ConfigureError(f"unknown provider {provider!r}; choose from {', '.join(PROVIDERS)}")
    values = dict(PROVIDER_DEFAULTS[provider])
    if base_url:
        values["LLM_BASE_URL"] = base_url
    if model:
        values["LLM_MODEL"] = model
    if provider != "none" and api_key:
        values["LLM_API_KEY"] = api_key
    return values


def render_env(existing: str | None, values: dict) -> str:
    """Existing .env text with the managed keys replaced; unrelated lines kept.

    A managed key this run writes takes its new value at the line's first
    position. A managed key it does not write — ``LLM_FALLBACK_URL`` and
    ``LLM_CLASSIFY_MODEL``, which no question covers, or the model keys under
    provider ``none`` — was not asked about, so its line stays exactly as the
    user wrote it (Security SE07-F090).
    """
    kept: list[str] = []
    written: set[str] = set()
    for raw in (existing or "").split("\n"):
        line = raw.rstrip("\r")
        key = None
        if "=" in line and not line.strip().startswith("#"):
            key = line.split("=", 1)[0].strip()
        if key in MANAGED_KEYS and key in values:
            if key not in written:
                kept.append(f"{key}={_format(values[key])}")
                written.add(key)
            continue
        kept.append(line)
    while kept and kept[-1] == "":
        kept.pop()
    for key in MANAGED_KEYS:
        if key in values and key not in written:
            kept.append(f"{key}={_format(values[key])}")
    return "\n".join(kept) + "\n"


def write_env(path: str, text: str) -> str:
    """Write atomically with mode 0600 and return the real path written."""
    real = os.path.realpath(path)
    parent = os.path.dirname(real) or "."
    if not os.path.isdir(parent):
        raise ConfigureError(f"directory does not exist: {parent}")
    tmp = f"{real}.tmp-{os.getpid()}"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", **_IO) as fh:
            fh.write(text)
        os.replace(tmp, real)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    os.chmod(real, 0o600)
    return real


def configure_interactive(env_path: str = ".env") -> ConfigureResult:
    """One question per line, each with a default; Enter takes the default.

    With no terminal the answers come from stdin, one line each, and EOF on a
    question takes its default too.
    """
    real = os.path.realpath(env_path)
    current = read_env(real)
    current_provider = normalize_provider(current.get("LLM_PROVIDER", ""))
    if current_provider is None:
        current_provider = ""
    default_provider = current_provider or "ollama"
    provider = _ask(
        f"LLM provider? [{' / '.join(PROVIDERS)}, default: {default_provider}]",
        default=default_provider,
        accept=lambda answer: normalize_provider(answer) is not None,
        normalize=normalize_provider,
    )
    if provider == "none":
        values = dict(PROVIDER_DEFAULTS["none"])
    else:
        same = provider == current_provider
        base_default = PROVIDER_DEFAULTS[provider]["LLM_BASE_URL"]
        model_default = PROVIDER_DEFAULTS[provider]["LLM_MODEL"]
        if same:
            base_default = current.get("LLM_BASE_URL") or base_default
            model_default = current.get("LLM_MODEL") or model_default
        base_url = _ask(f"Base URL [default: {base_default}]", default=base_default, accept=_valid_url)
        model = _ask(f"Model [default: {model_default}]", default=model_default, accept=_nonempty)
        key_now = current.get("LLM_API_KEY") or os.environ.get("LLM_API_KEY", "")
        if key_now:
            sys.stderr.write("API key [default: keep current; hidden input]\n")
        else:
            sys.stderr.write("API key [default: none; hidden input]\n")
        sys.stderr.flush()
        api_key = _read_secret()
        values = provider_values(provider, base_url=base_url, model=model, api_key=api_key or key_now or None)
    return _write(real, values)


def configure_flags(
    provider: str,
    base_url: str | None = None,
    model: str | None = None,
    api_key_env: str | None = None,
    env_path: str = ".env",
) -> ConfigureResult:
    """The non-interactive form: every answer arrives as a flag."""
    name = normalize_provider(provider or "")
    if name is None:
        raise ConfigureError(f"unknown provider {provider!r}; choose from {', '.join(PROVIDERS)}")
    real = os.path.realpath(env_path)
    if base_url is not None and not _valid_url(base_url):
        raise ConfigureError(f"--base-url must be an http(s) URL, got {base_url!r}")
    if model is not None and not _nonempty(model):
        raise ConfigureError("--model cannot be empty")
    api_key = None
    if api_key_env is not None:
        if not _ENV_NAME.match(api_key_env):
            raise ConfigureError(f"--api-key-env needs an environment variable name, got {api_key_env!r}")
        api_key = os.environ.get(api_key_env, "")
        if not api_key:
            raise ConfigureError(
                f"environment variable {api_key_env} is not set; the key is never passed as an argument"
            )
    if name != "none" and api_key is None:
        api_key = read_env(real).get("LLM_API_KEY") or None
    return _write(real, provider_values(name, base_url, model, api_key))


def _ask(prompt: str, *, default: str, accept, normalize=None) -> str:
    """Print the prompt, read one line; empty or EOF returns the default."""
    while True:
        sys.stderr.write(f"{prompt}: ")
        sys.stderr.flush()
        try:
            answer = input().strip()
        except EOFError:
            answer = ""
        if not answer:
            return default
        if accept(answer):
            return normalize(answer) if normalize else answer
        sys.stderr.write("not a valid answer, try again\n")


def _read_secret() -> str:
    if sys.stdin.isatty():
        return getpass.getpass("")
    return sys.stdin.readline().rstrip("\r\n")


def _valid_url(value: str) -> bool:
    return bool(_URL.match(value.strip()))


def _nonempty(value: str) -> bool:
    return bool(value.strip())


def _format(value: str) -> str:
    if "\n" in value or '"' in value:
        raise ConfigureError("a value cannot contain a line break or a double quote")
    return f'"{value}"' if _NEEDS_QUOTES.search(value) else value


def _backup(real: str, text: str) -> str:
    """A 0600 copy of the file as it was, next to it: ``<file>.elixis-backup-<stamp>``.

    The stamp is the local time to the second; a second run in the same
    second gets ``-1``, ``-2``, ... (the same scheme as ``elixis install-soul``).
    """
    base = f"{real}.elixis-backup-{time.strftime('%Y%m%d-%H%M%S')}"
    candidate, number = base, 1
    while os.path.lexists(candidate):
        candidate = f"{base}-{number}"
        number += 1
    fd = os.open(candidate, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", **_IO) as fh:
        fh.write(text)
    os.chmod(candidate, 0o600)  # whatever the umask allowed, the copy is private
    return candidate


def _write(real: str, values: dict) -> ConfigureResult:
    try:
        with open(real, **_IO) as fh:
            existing = fh.read()
    except FileNotFoundError:
        existing = None
    except OSError as exc:
        raise ConfigureError(f"cannot read {real}: {exc}") from exc
    text = render_env(existing, values)
    backup = None
    kept: tuple = ()
    try:
        if existing is not None:
            if text != existing:
                backup = _backup(real, existing)
            kept = tuple(k for k in MANAGED_KEYS if k not in values and k in read_env(real))
        path = write_env(real, text=text)
    except OSError as exc:
        creates = "create" if existing is None else "rewrite"
        raise ConfigureError(f"cannot {creates} {real}: {exc}") from exc
    return ConfigureResult(path=path, values=values, backup=backup, kept=kept)
