"""Elixis pattern synthesis engine."""

import os as _os

__version__ = "1.1.0"


def dotenv_paths():
    """Where .env is read from at import; the first file sets a key, the rest skip it.

    The working directory first (where `elixis configure` writes it), then the
    directory above the package (the repository root in a checkout). Values
    already in the environment always win, so deployments keep control.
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
    variables so real deployments keep control.
    """
    for candidate in [path] if path else dotenv_paths():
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
            if key and key not in _os.environ:
                _os.environ[key] = value
    return {}


_load_dotenv()
