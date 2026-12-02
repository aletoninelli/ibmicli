"""User-defined tasks and their step syntax.

Tasks live in global config.toml or the explicit project's ibmiproj.toml.
This module has no configuration or IBM i dependencies, so config.py can
import it without a cycle. commands/run.py supplies placeholder values.
Unprefixed steps are CL commands, including misspelled local commands.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from string import Formatter

# A CLI-prefixed step reenters the same command application.
CLI_PREFIX = "ibmicli"

# RCMD steps run in the FTP job, preserving its library list
# for subsequent steps. ADDLIBLE, CHGLIBL and environment CALLs
# belong here. Normal CL runs in a child QShell job;
# its state changes disappear when it exits.
JOB_PREFIX = "job:"

# Local shell commands need an explicit prefix;
# without it, a step would be sent to IBM i as CL.
SH_PREFIX = "sh:"

# Task inclusion replaces a step with another task's steps.
# This keeps repeated deploy, setup or compilation sequences
# in one definition.
# Flattening happens before execution in commands/run.py.
# Included steps use the outer task's source and environment,
# and dry-run displays the flattened sequence.
TASK_PREFIX = "task:"

# An explicit CL prefix, the same as no prefix. It exists so that CL
# can be written as 'cl?:' too.
CL_PREFIX = "cl:"

# 'job?:', 'sh?:' and 'cl?:' mark a step whose failure does not stop the
# task: CRTSRCPF of a file that already exists, DLTOBJ of a missing object,
# a final cleanup. ibmicli and task: steps have no '?' form.
TOLERANT_MARK = "?"

# TASK disappears during flattening; only executable kinds
# reach the runner.
CLI, SH, JOB, CL, TASK = "cli", "sh", "job", "cl", "task"

# Prefix words that accept the '?' form, with their kinds.
_TOLERANT_KINDS = (("job", JOB), ("sh", SH), ("cl", CL))

# Placeholder descriptions in display order for
# 'ibmicli tasks --guide'.
PLACEHOLDERS: tuple[tuple[str, str], ...] = (
    ("member", "uppercase member name: HELLO"),
    ("file", "local file path as supplied on the command line"),
    ("dir", "local file folder"),
    ("name", "local filename with extension: HELLO.sqlrpgle"),
    ("ext", "local file extension: sqlrpgle"),
    ("srctype", "member SRCTYPE: SQLRPGLE"),
    ("srcfile", "source file: project folder in LIBRARY/SOURCEFILE/file"),
    ("env", "environment name: 'env' of the source app"),
    ("objlib", "object library: app 'objlib', otherwise the current library"),
    ("objname", "object name: the member, unless changed with -var objname= or in F6"),
    ("srclib", "source library: library folder in the app"),
    ("curlib", "environment current library"),
)

KNOWN = {name for name, _ in PLACEHOLDERS}

# Where OPTION(*EVENTF) writes when the task does not say otherwise:
# OBJ({objlib}/{objname}). A task compiling elsewhere (QTEMP, a sandbox,
# a build program with its own OBJLIB) writes its own 'eventf'.
EVENTF_DEFAULT = "{objlib}/{objname}"

# Source-dependent placeholders require -src.
# Standalone shell or CL tasks need no invented member.
SOURCE = frozenset(
    {"member", "objname", "file", "dir", "name", "ext", "srctype", "srcfile"}
)

# Environment or project-dependent values.
# Tasks without these values or environment setup
# can run without an environment.
FROM_ENV = frozenset({"env", "objlib", "srclib", "curlib"})


@dataclass(frozen=True)
class Param:
    """A CL parameter of a group: KEYWORD(value) when the value is not empty.

    default None means not written here: an included task or the [params]
    catalog can supply it. An empty default is explicit.
    """

    name: str
    default: str | None = None
    values: tuple[str, ...] = ()  # Proposed in the window; others are accepted.


# Group -> keyword -> parameter, in configuration order.
Groups = dict[str, dict[str, Param]]


@dataclass(frozen=True)
class Task:
    """A named sequence of steps."""

    name: str
    label: str = ""
    ext: tuple[str, ...] = ()
    env: bool = True  # Set up the environment before the first CL.
    steps: tuple[str, ...] = ()
    # LIBRARY/MEMBER of the event file read after a failed compilation,
    # with placeholders. Empty means EVENTF_DEFAULT.
    eventf: str = ""
    # Parameter groups written in the task: {crtpgm} in a step becomes all
    # the parameters of group crtpgm that have a value. Pairs, so the task
    # stays hashable. tasks_for() completes them with the [params] catalog.
    params: tuple[tuple[str, tuple[Param, ...]], ...] = ()
    # Groups or parameters written wrong, for problems().
    params_errors: tuple[str, ...] = ()

    @property
    def groups(self) -> Groups:
        """Parameter groups by name and keyword."""
        return {group: {p.name: p for p in params} for group, params in self.params}

    @property
    def title(self) -> str:
        """Display label, falling back to the task name."""
        return self.label or self.name

    def accepts(self, ext: str) -> bool:
        """Whether the task accepts an extension; no filter accepts all."""
        return not self.ext or ext.strip().lstrip(".").lower() in self.ext

    @property
    def needs_ibmi(self) -> bool:
        """Whether at least one step is a CL or job command."""
        return any(kind_of(step) in (CL, JOB) for step in self.steps)


# Quote placeholder values in steps that are split into words,
# so paths containing spaces remain one argument.
QUOTED = (CLI, SH)


def _prefixed(text: str) -> tuple[str, bool, int] | None:
    """Kind, tolerance and prefix length of 'job:', 'sh:', 'cl:' or their '?' forms."""
    low = text.lower()
    for word, kind in _TOLERANT_KINDS:
        for mark, tolerant in ((":", False), (TOLERANT_MARK + ":", True)):
            if low.startswith(word + mark):
                return kind, tolerant, len(word + mark)
    return None


def kind_of(step: str) -> str:
    """Classify a step: CLI, SH, JOB, CL or TASK."""
    text = step.strip()
    found = _prefixed(text)
    if found is not None:
        return found[0]
    if text.lower().startswith(TASK_PREFIX):
        return TASK
    first = text.split(maxsplit=1)[0].lower() if text else ""
    return CLI if first == CLI_PREFIX else CL


def tolerant(step: str) -> bool:
    """Whether a failure of this step lets the task go on ('job?:', 'sh?:', 'cl?:')."""
    found = _prefixed(step.strip())
    return found is not None and found[1]


def body(step: str) -> str:
    """Step without its kind prefix."""
    text = step.strip()
    found = _prefixed(text)
    if found is not None:
        return text[found[2]:].strip()
    kind = kind_of(text)
    if kind == TASK:
        return text[len(TASK_PREFIX):].strip()
    if kind == CLI:
        # 'ibmicli deploy -src X' -> 'deploy -src X'; a bare prefix does nothing.
        _, _, rest = text.partition(" ")
        return rest.strip()
    return text


def used(step: str) -> list[str]:
    """Placeholders in first-use order."""
    found = []
    for _, name, _, _ in Formatter().parse(step):
        if name and name not in found:
            found.append(name)
    return found


def param_ref(name: str) -> tuple[str, str]:
    """A -var name: 'crtpgm.usrprf' -> ('crtpgm', 'USRPRF')."""
    group, _, keyword = name.partition(".")
    return group.lower(), keyword.upper()


def merged(outer: Groups, inner: Groups) -> Groups:
    """Groups of both; outer defaults and values win, inner order is kept."""
    found: Groups = {group: dict(params) for group, params in inner.items()}
    for group, params in outer.items():
        mine = found.setdefault(group, {})
        for name, param in params.items():
            under = mine.get(name)
            mine[name] = param if under is None else Param(
                name,
                under.default if param.default is None else param.default,
                param.values or under.values,
            )
    return found


def with_catalog(task: Task, catalog: Groups, errors: tuple[str, ...] = ()) -> Task:
    """Task completed with the [params] groups its steps use."""
    names = {holder for step in task.steps if kind_of(step) != TASK
             for holder in used(step)}
    shared = {group: params for group, params in catalog.items() if group in names}
    if not shared and not (errors and names - KNOWN):
        return task
    groups = merged(task.groups, shared)
    return replace(
        task,
        params=tuple((group, tuple(params.values())) for group, params in groups.items()),
        params_errors=(*task.params_errors, *errors),
    )


def filled(text: str, values: dict[str, str]) -> str:
    """Replace built-in placeholders that have a value; leave other braces alone."""
    return re.sub(
        r"\{(\w+)\}",
        lambda match: (values.get(match[1]) or match[0]) if match[1] in KNOWN else match[0],
        text,
    )


def in_value(text: str) -> list[str]:
    """Built-in placeholders inside a parameter value."""
    return [name for name in re.findall(r"\{(\w+)\}", text) if name in KNOWN]


def problems(task: Task, known: set[str] | None = None) -> list[str]:
    """Definition problems that can be found without source or environment values.

    Invalid tasks are listed with their problems and refused by run, without
    breaking unrelated CLI commands. known also validates included task names.
    """
    found = []
    if not task.steps:
        found.append("no steps: missing 'steps'")
    for step in task.steps:
        kind = kind_of(step)
        name = body(step)
        if kind == CL and step.strip().lower().startswith(
                ("task" + TOLERANT_MARK, CLI_PREFIX + TOLERANT_MARK)):
            # Otherwise 'task?: x' would go to IBM i as CL and fail there.
            found.append(f"'?' works only with job:, sh: and cl:, not in: {step.strip()}")
            continue
        if not name:
            found.append(f"empty step: {step.strip() or '(empty line)'}")
            continue
        if kind == TASK:
            if name == task.name:
                found.append(f"'task: {name}' includes itself")
            elif known is not None and name not in known:
                found.append(f"'task: {name}' does not exist")
            continue
        for placeholder in used(step):
            if placeholder in KNOWN:
                continue
            if placeholder not in task.groups:
                found.append(f"unknown placeholder {{{placeholder}}} in: {step}"
                             f" (a group of parameters goes in [params.GROUP])")
            elif kind not in (CL, JOB):
                found.append(f"{{{placeholder}}}: parameters work only in CL steps, not in: {step}")
    if task.eventf:
        library, slash, member = task.eventf.partition("/")
        if not slash or not library.strip() or not member.strip() or "/" in member:
            found.append(f"eventf must be LIBRARY/MEMBER, not: {task.eventf}")
        for placeholder in used(task.eventf):
            if placeholder not in KNOWN:
                found.append(f"unknown placeholder {{{placeholder}}} in eventf: {task.eventf}")
    found += task.params_errors
    return found


def _texts(value: object) -> tuple[str, ...]:
    """A string or sequence -> tuple of nonempty strings."""
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple)):
        return ()
    return tuple(str(item).strip() for item in value if str(item).strip())


def _param(name: str, value: object) -> Param | None:
    """KEYWORD = "default", ["values"] or { default = "...", values = [...] }."""
    if isinstance(value, str):
        return Param(name, value.strip())
    if isinstance(value, list):
        return Param(name, None, _texts(value))
    if isinstance(value, dict) and not set(value) - {"default", "values"}:
        default = value.get("default")
        if default is None or isinstance(default, str):
            return Param(name, None if default is None else default.strip(),
                         _texts(value.get("values")))
    return None


def read_params(raw: object) -> tuple[Groups, tuple[str, ...]]:
    """Read parameter groups; mistakes are returned for problems()."""
    if raw is None:
        return {}, ()
    if not isinstance(raw, dict):
        return {}, ("params must be a table: [params.crtpgm]",)
    groups: Groups = {}
    errors: list[str] = []
    for group, entries in raw.items():
        key = str(group).strip().lower()
        if not key.isidentifier() or key in KNOWN:
            errors.append(f"params: '{group}' cannot be a group name")
            continue
        if not isinstance(entries, dict):
            errors.append(f"params.{group} must be a table: [params.{group}]")
            continue
        found = groups.setdefault(key, {})
        for name, value in entries.items():
            keyword = str(name).strip().upper()
            param = _param(keyword, value) if keyword.isalnum() else None
            if param is None:
                errors.append(f"params.{group}.{name}: write \"default\", [\"VALUE\", ...] "
                              "or { default = \"...\", values = [...] }")
            else:
                found[keyword] = param
    return groups, tuple(errors)


def read(raw: object) -> dict[str, Task]:
    """Read only tasks present in configuration.

    Missing and empty task sections both mean no tasks. There is no fallback.
    """
    if not isinstance(raw, dict):
        return {}

    tasks: dict[str, Task] = {}
    for name, values in raw.items():
        if not isinstance(values, dict):
            continue
        key = str(name).strip()
        if not key:
            continue
        groups, errors = read_params(values.get("params"))
        if "ask" in values:
            errors += ("'ask' is no longer supported: use params ('ibmicli tasks --guide')",)
        tasks[key] = Task(
            name=key,
            label=str(values.get("label", "") or "").strip(),
            ext=tuple(
                item.lstrip(".").lower() for item in _texts(values.get("ext"))
            ),
            env=bool(values.get("env", True)),
            steps=_texts(values.get("steps")),
            eventf=str(values.get("eventf", "") or "").strip(),
            params=tuple((group, tuple(params.values())) for group, params in groups.items()),
            params_errors=errors,
        )
    return tasks
