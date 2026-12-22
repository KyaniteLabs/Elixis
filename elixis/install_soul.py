"""`elixis install-soul`: write a synthesized identity where an agent reads it.

Standard library only. Every target is idempotent: a second run finds the
managed text in place and changes nothing. Before the first write into an
existing file a copy is kept next to it as ``<file>.elixis-backup-<stamp>``.
"""

from __future__ import annotations

import difflib
import os
import shutil
import sys
import time
from dataclasses import dataclass

AGENTS = ("claude-code", "cursor", "windsurf", "openclaw")
DEFAULT_AGENT = "claude-code"
AGENT_QUESTION = (
    "Install into which agent? [claude-code / cursor / windsurf / openclaw, default: claude-code]"
)

# Claude Code reads `@path` import lines from its memory files; a home path
# is the documented form for a user-level file. It must stay a bare line:
# imports inside code spans or code blocks are not evaluated.
CLAUDE_IMPORT_LINE = "@~/.claude/elixis-SOUL.md"
BLOCK_START = "# ---- elixis soul (managed by `elixis install-soul`) ----"
BLOCK_END = "# ---- end elixis soul ----"

# Project rule files, written in the project directory.
_RULES_FILE = {"cursor": ".cursorrules", "windsurf": ".windsurfrules"}

_IO = dict(encoding="utf-8", errors="surrogateescape")


class InstallError(Exception):
    """A usage problem; the message is meant for the person at the terminal."""


@dataclass(frozen=True)
class Target:
    """One file this command writes; ``render`` gives the text it should hold."""

    agent: str
    path: str
    kind: str  # "whole" | "block" | "import"

    def render(self, soul: str, existing: str | None) -> str:
        if self.kind == "whole":
            return soul if soul.endswith("\n") else soul + "\n"
        if self.kind == "block":
            return _with_block(soul, existing)
        return _with_import(existing)


def ask_agent() -> str:
    """The one question this command asks; Enter takes the default."""
    sys.stderr.write(f"{AGENT_QUESTION}: ")
    sys.stderr.flush()
    try:
        answer = input().strip().lower()
    except EOFError:
        answer = ""
    answer = answer or DEFAULT_AGENT
    if answer not in AGENTS:
        raise InstallError(f"unknown agent {answer!r}; choose from {', '.join(AGENTS)}")
    return answer


def resolve_targets(agent: str | None, directory: str | None = None, path: str | None = None) -> list[Target]:
    """The files one invocation writes, in the order it writes them."""
    if path is not None:
        if agent in AGENTS:
            raise InstallError(f"--agent {agent} has a fixed target; drop --path or pass a label of your own")
        return [Target(agent or "custom", _real(path), "whole")]
    if agent is None:
        raise InstallError(f"--agent is required (one of {', '.join(AGENTS)}), or --path <file> for any other target")
    if agent not in AGENTS:
        raise InstallError(f"unknown agent {agent!r}; use --path <file> for any other target")
    if directory is not None and agent not in _RULES_FILE:
        raise InstallError(f"--dir applies to cursor and windsurf only, not {agent}")
    home = os.path.expanduser("~")
    if agent == "claude-code":
        folder = os.path.join(home, ".claude")
        return [
            Target(agent, _real(os.path.join(folder, "elixis-SOUL.md")), "whole"),
            Target(agent, _real(os.path.join(folder, "CLAUDE.md")), "import"),
        ]
    if agent in _RULES_FILE:
        return [Target(agent, _real(os.path.join(directory or os.getcwd(), _RULES_FILE[agent])), "block")]
    return [Target(agent, _real(os.path.join(home, ".openclaw", "workspace", "SOUL.md")), "whole")]


def install(soul: str, targets: list[Target], *, dry_run: bool = False, out=None) -> int:
    """Write every target; returns the exit status."""
    out = out if out is not None else sys.stdout
    stamp = time.strftime("%Y%m%d-%H%M%S")
    for target in targets:
        _apply(target, soul, dry_run=dry_run, stamp=stamp, out=out)
    return 0


def _apply(target: Target, soul: str, *, dry_run: bool, stamp: str, out) -> None:
    existing = _read(target.path)
    new = target.render(soul, existing)
    if existing is not None and new == existing:
        print(f"unchanged: {target.path}", file=out)
        return
    size = _bytes(new)
    if dry_run:
        state = "new file" if existing is None else f"replaces {_bytes(existing)} bytes"
        print(f"would write: {target.path} ({size} bytes, {state})", file=out)
        before = (existing or "").splitlines(keepends=True)
        after = new.splitlines(keepends=True)
        diff = difflib.unified_diff(
            before,
            after,
            fromfile=target.path if existing is not None else "/dev/null",
            tofile=target.path,
        )
        for line in diff:
            print(line if line.endswith("\n") else line + "\n", end="", file=out)
        return
    backup = None
    if existing is not None:
        backup = _backup_path(target.path, stamp)
        shutil.copy2(target.path, backup)
        print(f"backup: {backup}", file=out)
    mode = None
    if existing is not None:
        mode = os.stat(target.path).st_mode & 0o777
    _write(target.path, new, mode)
    print(f"installed: {target.agent} -> {target.path} ({size} bytes, backup {backup or 'none'})", file=out)


def _with_block(soul: str, existing: str | None) -> str:
    """Replace the managed block, or append it once to what is there."""
    block = f"{BLOCK_START}\n{soul.rstrip(chr(10))}\n{BLOCK_END}\n"
    if existing is None:
        return block
    start = existing.find(BLOCK_START)
    end = existing.find(BLOCK_END, start + len(BLOCK_START)) if start >= 0 else -1
    if start >= 0 and end >= 0:
        end += len(BLOCK_END)
        if existing[end : end + 1] == "\n":
            end += 1
        return existing[:start] + block + existing[end:]
    head = existing if not existing or existing.endswith("\n") else existing + "\n"
    return head + ("\n" if head.strip() else "") + block


def _with_import(existing: str | None) -> str:
    """The memory file with exactly one import line; everything else kept."""
    kept = [line for line in (existing or "").split("\n") if line.strip() != CLAUDE_IMPORT_LINE]
    text = "\n".join(kept)
    if not text.strip():
        return CLAUDE_IMPORT_LINE + "\n"
    if not text.endswith("\n"):
        text += "\n"
    if not text.endswith("\n\n"):
        text += "\n"
    return text + CLAUDE_IMPORT_LINE + "\n"


def _backup_path(path: str, stamp: str) -> str:
    """`<file>.elixis-backup-<stamp>`, numbered when two runs share a second."""
    base = f"{path}.elixis-backup-{stamp}"
    candidate, number = base, 1
    while os.path.exists(candidate):
        candidate = f"{base}-{number}"
        number += 1
    return candidate


def _read(path: str) -> str | None:
    try:
        with open(path, **_IO) as fh:
            return fh.read()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise InstallError(f"cannot read {path}: {exc}") from exc


def _write(path: str, text: str, mode: int | None) -> None:
    parent = os.path.dirname(path) or "."
    try:
        os.makedirs(parent, exist_ok=True)
        tmp = f"{path}.elixis-tmp-{os.getpid()}"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode if mode is not None else 0o666)
        try:
            with os.fdopen(fd, "w", **_IO) as fh:
                fh.write(text)
            os.replace(tmp, path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
        if mode is not None:
            os.chmod(path, mode)
    except OSError as exc:
        raise InstallError(f"cannot write {path}: {exc}") from exc


def _real(path: str) -> str:
    return os.path.realpath(os.path.abspath(os.path.expanduser(path)))


def _bytes(text: str) -> int:
    return len(text.encode("utf-8", "surrogateescape"))
