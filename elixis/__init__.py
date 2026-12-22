"""Elixis pattern synthesis engine."""

import os as _os

__version__ = "1.1.0"

# The keys a .env found in the working directory may set at import: exactly
# the LLM_* keys `elixis configure` writes (configure.MANAGED_KEYS; a test in
# tests/test_configure.py keeps the two equal). Nothing else in that file is
# trusted, so a repository that ships a .env cannot redirect proxies, replace
# the TLS trust store or grant admin to whoever runs `python -m elixis` inside
# it (Security SE07-F089). The file next to the package keeps every key.
CWD_ENV_KEYS = frozenset(
    {
        "LLM_PROVIDER",
        "LLM_BASE_URL",
        "LLM_FALLBACK_URL",
        "LLM_MODEL",
        "LLM_CLASSIFY_MODEL",
        "LLM_API_KEY",
    }
)


def dotenv_paths():
    """Where .env is read from at import; the first file sets a key, the rest skip it.

    The working directory first (where `elixis configure` writes it; only
    ``CWD_ENV_KEYS`` are taken from there), then the directory above the
    package (the repository root in a checkout; every key). Values already in
    the environment always win, so deployments keep control.
    """
    package_root = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
    paths = []
    try:
        paths.append(_os.path.join(_os.getcwd(), ".env"))
    except OSError:
        pass
    paths.append(_os.path.join(package_root, ".env"))
    return paths


def _load_dotenv(path=None):
    """Load .env into os.environ (values already set win).

    Stdlib-only replacement for python-dotenv. Ignores comments and blank
    lines; does not expand values; never overrides existing environment
    variables so real deployments keep control. With ``path`` exactly that
    file is read and every key is taken. Without it the candidates come from
    ``dotenv_paths()``: the working-directory file may set only
    ``CWD_ENV_KEYS``, the package directory's file every key (when the two are
    the same file, as when running from a checkout root, it is the package
    file, so every key is taken, as before).
    """
    if path:
        candidates = [(path, None)]
    else:
        paths = dotenv_paths()
        candidates = [(candidate, CWD_ENV_KEYS) for candidate in paths[:-1]]
        candidates.append((paths[-1], None))
    for candidate, allowed in candidates:
        try:
            with open(candidate, encoding="utf-8") as f:
                lines = f.readlines()
        except Exception:
            continue  # no/unreadable .env — fall back to process environment and defaults
        for line in lines:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip().strip("'\"")
            if key and key not in _os.environ and (allowed is None or key in allowed):
                _os.environ[key] = value
    return {}


_load_dotenv()
