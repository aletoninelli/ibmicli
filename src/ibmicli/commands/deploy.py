"""Upload local files to IBM i source members."""

from __future__ import annotations

import re
from pathlib import Path

from .. import output
from .. import session as sessions
from ..config import Config
from ..naming import InvalidName, split_file
from ..session import Session, SessionError, read_local

# Member text: "%TEXT description" in a comment near the top of the source,
# in any language (the convention of IBM's TOBi). Only the first lines are
# read, so a %TEXT inside the code further down does not count.
TEXT_LINES = 20
TEXT_MAX = 50
_TEXT = re.compile(r"%TEXT\s+(.*)", re.IGNORECASE)
_COMMENT_END = re.compile(r"\s*\*/\s*$")


def text_of(source: str) -> str | None:
    """The %TEXT of a source, or None when it has none."""
    for line in source.splitlines()[:TEXT_LINES]:
        found = _TEXT.search(line)
        if found:
            text = _COMMENT_END.sub("", found.group(1)).strip()
            return text or None
    return None


def run(
    cfg: Config,
    library: str,
    srcfile: str,
    files: list[Path],
    dry_run: bool = False,
    srctype: str | None = None,
    text: str | None = None,
) -> int:
    """Number of files not transferred.

    text replaces the %TEXT of the source; "" blanks the member text.
    """
    failures = 0
    session = sessions.acquire(cfg)
    try:
        for target in files:
            if not _deploy_one(cfg, session, library, srcfile, target, dry_run, srctype, text):
                failures += 1
    finally:
        sessions.release(session)
    return failures


def _deploy_one(
    cfg: Config,
    session: Session,
    library: str,
    srcfile: str,
    target: Path,
    dry_run: bool,
    srctype_override: str | None,
    text_override: str | None,
) -> bool:
    if not target.is_file():
        output.skip(f"{target}  (file not found)")
        return False

    try:
        member, ext = split_file(target)
    except InvalidName as exc:
        output.skip(f"{target}  ({exc})")
        return False

    srctype = ""
    if srctype_override:
        srctype = srctype_override.upper()
    elif cfg.set_srctype and ext:
        srctype = cfg.srctype_for(ext)

    remote = f"{library}/{srcfile}({member})"

    try:
        data = read_local(target, cfg)
    except SessionError as exc:
        output.fail(f"{target}  ->  {remote}")
        output.note(str(exc))
        return False
    # The text as it reaches the member: in the server character set.
    text = text_override if text_override is not None else text_of(data.decode(cfg.remote_charset))
    if text and len(text) > TEXT_MAX:
        output.note(f"{target}: member text longer than {TEXT_MAX} characters, cut to {text[:TEXT_MAX]!r}")
        text = text[:TEXT_MAX].rstrip()

    desc = remote + (f"  type {srctype}" if srctype else "")
    if text is not None:
        desc += f"  text '{text}'" if text else "  text *BLANK"

    if dry_run:
        output.dry(f"{target}  ->  {desc}")
        return True

    try:
        session.put(library, srcfile, member, data)
    except SessionError as exc:
        output.fail(f"{target}  ->  {desc}")
        output.note(str(exc))
        return False

    if srctype or text is not None:
        _set_attributes(session, library, srcfile, member, srctype, text, target)
    output.ok(f"{target}  ->  {desc}")
    return True


def _set_attributes(
    session: Session,
    library: str,
    srcfile: str,
    member: str,
    srctype: str,
    text: str | None,
    target: Path,
) -> None:
    """Set SRCTYPE and TEXT after upload, including newly created members.

    Missing SRCTYPE appears as *BLANK in RDI. Without text the member keeps
    the one it has. Failure here does not invalidate an otherwise
    successful upload.
    """
    params = []
    if srctype:
        params.append(f"SRCTYPE({srctype})")
    if text is not None:
        params.append("TEXT('" + text.replace("'", "''") + "')" if text else "TEXT(*BLANK)")
    try:
        session.rcmd(f"CHGPFM FILE({library}/{srcfile}) MBR({member}) " + " ".join(params))
    except SessionError as exc:
        output.note(f"{target} uploaded but {' '.join(params)} was not set: {exc}")
