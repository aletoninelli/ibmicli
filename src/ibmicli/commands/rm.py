"""Delete source members on IBM i together with their local files."""

from __future__ import annotations

import sys
from pathlib import Path

import typer

from .. import output
from .. import session as sessions
from ..config import Config
from ..naming import InvalidName, split_file
from ..session import SessionError


def run(
    cfg: Config,
    library: str,
    srcfile: str,
    files: list[Path],
    dry_run: bool = False,
    force: bool = False,
) -> int:
    """Exit code: 0 all deleted, 1 something not deleted, 2 not confirmed.

    The member goes first: if IBM i refuses, the local file stays, so the
    source is never lost on both sides. A member that is not on IBM i is
    not an error (the wanted state is already there): only the local file
    is deleted.
    """
    wanted: list[tuple[Path, str]] = []
    failures = 0
    for target in files:
        try:
            member, _ext = split_file(target)
        except InvalidName as exc:
            output.skip(f"{target}  ({exc})")
            failures += 1
            continue
        wanted.append((target, member))
    if not wanted:
        return 1

    def remote(member: str) -> str:
        return f"{library}/{srcfile}({member})"

    if dry_run:
        for target, member in wanted:
            local = str(target) if target.is_file() else f"{target} (no local file)"
            output.dry(f"delete {local}  and  {remote(member)}")
        return 1 if failures else 0

    if not force and not _confirmed(wanted, remote):
        return 2

    session = sessions.acquire(cfg)
    try:
        try:
            present = set(session.members(library, srcfile))
        except SessionError as exc:
            output.fail(f"{library}/{srcfile}  (could not list members)")
            output.note(str(exc))
            return 1
        for target, member in wanted:
            if not _delete_one(session, library, srcfile, target, member, member in present, remote):
                failures += 1
    finally:
        sessions.release(session)
    return 1 if failures else 0


def _confirmed(wanted: list[tuple[Path, str]], remote) -> bool:
    """Ask before deleting; without a terminal require -f instead."""
    if not sys.stdin.isatty():
        output.error("rm deletes without undo: confirm with -f when there is no terminal")
        return False
    for target, member in wanted:
        output.info(f"  {target}  and  {remote(member)}")
    what = "this member" if len(wanted) == 1 else f"these {len(wanted)} members"
    return typer.confirm(f"Delete {what} on IBM i and the local files?", default=False)


def _delete_one(session, library, srcfile, target: Path, member: str, on_ibmi: bool, remote) -> bool:
    deleted = []
    local = target.is_file()
    if not on_ibmi and not local:
        output.skip(f"{target}  (neither the local file nor {remote(member)} exist)")
        return False
    if on_ibmi:
        try:
            session.delete(library, srcfile, member)
        except SessionError as exc:
            output.fail(f"{remote(member)}  (local file kept)")
            output.note(str(exc))
            return False
        deleted.append(remote(member))
    if local:
        try:
            target.unlink()
        except OSError as exc:
            output.fail(f"{target}  (member deleted, local file not)")
            output.note(str(exc))
            return False
        deleted.append(str(target))
    output.ok("deleted " + "  and  ".join(deleted))
    if not on_ibmi:
        output.note(f"{remote(member)} was not on IBM i")
    elif not local:
        output.note(f"{target}: no local file")
    return True
