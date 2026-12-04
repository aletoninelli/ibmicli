"""Attributes of an object already on the system, as parameter values for
the F6 window: rebuilding it must not lose what it had (ACTGRP, USRPRF...).

The group name is the command (crtpgm, crtsrvpgm), as in the catalog of
config.toml. Only the attributes that QSYS2.PROGRAM_INFO gives exactly as
the command's keyword are here: the module options (DBGVIEW, COMMIT...) are
not, because the object keeps only part of them and SET OPTION in the
source wins anyway.
"""

from __future__ import annotations

from .session import Session, SessionError

# Keyword -> PROGRAM_INFO column and IBM default of the command.
_PROGRAM = {
    "USRPRF": ("USER_PROFILE", "*USER"),
    "ALWUPD": ("ALLOW_UPDATE", "*YES"),
    "ALWLIBUPD": ("ALLOW_BOUND_SRVPGM_LIBRARY_UPDATE", "*NO"),
    "STGMDL": ("STORAGE_MODEL", "*SNGLVL"),
    "ARGOPT": ("ARGUMENT_OPTIMIZATION", "*NO"),
    "ALWRINZ": ("ALLOW_STATIC_STORAGE_REINIT", "*NO"),
}

# Group -> object type and its attributes.
GROUPS = {
    "crtpgm": ("*PGM", {"ACTGRP": ("ACTIVATION_GROUP", "*ENTMOD"), **_PROGRAM}),
    "crtsrvpgm": ("*SRVPGM", {"ACTGRP": ("ACTIVATION_GROUP", "*CALLER"), **_PROGRAM}),
}

# Marks the result row in the output of the QShell db2 utility.
_MARK = "ibmicli="


def read(session: Session, library: str, name: str, kind: str, columns: list[str]) -> dict[str, str] | None:
    """Columns of an ILE program or service program; None when it does not exist.
    An OPM program is not something CRTPGM rebuilds: it counts as missing."""
    row = " concat '|' concat ".join(f"coalesce({column}, '')" for column in columns)
    sql = (f"select '{_MARK}' concat {row} from qsys2.program_info"
           f" where program_library = '{library}' and program_name = '{name}'"
           f" and object_type = '{kind}' and program_type = 'ILE'")
    rc, lines = session.run_qsh(f'db2 "{sql}"')
    for line in lines:
        if line.strip().startswith(_MARK):
            return dict(zip(columns, line.strip()[len(_MARK):].split("|")))
    # No rows also ends with a status other than 0: only an SQLSTATE is an error.
    if rc != 0 and any("SQLSTATE" in line for line in lines):
        raise SessionError("cannot read the object: " + " ".join(line.strip() for line in lines))
    return None


def differences(
    attributes: dict[str, tuple[str, str]], found: dict[str, str], wanted: dict[str, str]
) -> dict[str, str]:
    """Keyword -> the object's value, where the run would give another one:
    the task's value, or the IBM default when the task leaves it out."""
    changed = {}
    for keyword, (column, default) in attributes.items():
        value = found.get(column, "").strip()
        if value and value.upper() != (wanted.get(keyword) or default).strip().upper():
            changed[keyword] = value
    return changed
