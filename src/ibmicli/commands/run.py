"""Execute configured tasks through run NAME.

Flatten task inclusions before resolving requirements or executing steps.
CLI steps reenter Typer, sh steps use the local shell, job steps use RCMD
and normal CL uses QShell. Pin one FTP session so library-list setup persists.

Source and environment are required only when used by steps. Resolve values
from the explicit project or -var; never guess from an unrelated folder or
fall back to the active environment.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path
from string import Formatter
from typing import Any

from .. import config as cfgmod
from .. import existing, output, project as prj, session as sessions, tasks as tasks_mod
from ..cl import Runner
from ..config import Config, ConfigError, Env
from ..naming import InvalidName, check_object, split_file
from ..tasks import CL, JOB, QUOTED, SH, TASK, Task

# Detect recursive ibmicli run calls before they hang
# the CLI in an endless task cycle.
_running: set[str] = set()


def run(
    cfg: Config,
    name: str,
    source: str | None = None,
    dry_run: bool = False,
    verbose: bool = False,
    app: Any = None,
    given: dict[str, str] | None = None,
    project: prj.Project | None = None,
    show_params: bool = False,
    show_current: bool = False,
) -> int:
    """Run a named task, optionally on a local source.

    Project tasks override global ones. Explicit given values override app
    and folder values; env=NAME also selects setup and current library.
    show_params prints the parameters as JSON, with the values a run would
    use, and runs nothing (VS Code). show_current prints the values of the
    object already there that the run would change (VS Code). Return 0 on
    success.
    """
    # Without a source, the current folder identifies the project app.
    # This lets standalone tasks in MYAPP/MYAPP_SRC/QRPGLESRC
    # use the MYAPP environment.
    start = Path(source) if source is not None else Path.cwd()
    available, _ = prj.tasks_for(cfg, project)

    task = cfg.require_task(name, available)
    if name in _running:
        raise ConfigError(f"task '{name}' calls itself: check its steps")

    trouble = tasks_mod.problems(task, known=set(available))
    if trouble:
        raise ConfigError(
            f"invalid task '{name}':\n       " + "\n       ".join(trouble)
        )

    # Flatten task inclusions before discovering requirements:
    # included steps can introduce additional placeholders.
    raw = _flatten(available, task)
    # Parameters, the task's own and those of the tasks it includes.
    groups = task_params(available, task)
    given = check_given(given or {}, groups)
    chosen = {name: given.pop(name) for name in list(given) if "." in name}
    # An explicit eventf is part of the task like its steps: its placeholders
    # need values. The default one is used only when its values exist.
    texts = _param_texts(groups, chosen)
    holders = _holders(task, raw, groups, texts)
    wanted = set(holders)

    member, ext = "", ""
    found = prj.resolve(cfg, project, start)
    here_app = project.app_of(start) if project is not None else None
    if source is None:
        _refuse_without_source(task, wanted - set(given))
    else:
        member, ext = split_file(Path(source))
        if not task.accepts(ext):
            wanted_ext = " or ".join(f".{e}" for e in task.ext)
            raise InvalidName(
                f"'{source}' is not a {wanted_ext} source"
                + (f" (extension .{ext})" if ext else " (no extension)")
                + f"\n       task '{name}' accepts only {wanted_ext}"
            )

    env = (cfg.named_env(given["env"]) if "env" in given
           else _env(cfg, here_app))
    # The environment's connection, if it names one, for the whole task.
    cfg = cfg.for_env(env)
    here = prj.library_at(project, start) if project is not None else ""
    values = _values(cfg, env, source, member, ext, found, here_app, here)
    values.update(given)
    # The object takes the member's name unless -var objname says otherwise.
    values.setdefault("objname", values["member"])
    # An explicit member override also controls the heading.
    member = values["member"]
    if show_params:
        print(json.dumps(_params_dict(raw, groups, values), ensure_ascii=False))
        return 0
    if show_current:
        try:
            print(json.dumps(_current(cfg, raw, groups, values), ensure_ascii=False))
        except sessions.SessionError as exc:
            output.error(str(exc))
            return 1
        return 0
    _refuse_missing(task, raw, holders, values, env, project, here_app, start)
    params = _param_values(texts, values)
    steps = [(tasks_mod.kind_of(step), tasks_mod.tolerant(step),
              _expand(task, step, values, params))
             for step in raw]

    # The arrow says where objects go: only when a step uses {objlib}.
    output.info(_heading(name, env, member, values["objlib"] if "objlib" in wanted else "",
                         cfg.selected if len(cfg.conns) > 1 else ""))

    _running.add(name)
    try:
        return _execute(
            cfg, task, env, member, steps, dry_run, verbose, app,
            Path(source) if source else None, _events(task, values), project,
        )
    finally:
        _running.discard(name)


# Validate and uppercase explicit IBM i object names
# just like project-derived names.
OBJECT_NAMES = {"member", "srclib", "srcfile", "objlib", "objname", "curlib"}


def check_given(
    given: dict[str, str], groups: tasks_mod.Groups | None = None
) -> dict[str, str]:
    """Validate explicit values: placeholders, or parameters as group.KEYWORD."""
    checked: dict[str, str] = {}
    for name, value in given.items():
        if "." in name:
            group, keyword = tasks_mod.param_ref(name)
            params = (groups or {}).get(group, {})
            if keyword not in params:
                raise InvalidName(
                    f"-var {name}: no such parameter in this task"
                    + (f"\n       {group}: {', '.join(params)}" if params else
                       f"\n       groups: {', '.join(groups or {}) or 'none'}")
                )
            if any(char in value for char in '"\r\n'):
                raise InvalidName(f"-var {name}: double quotes and line breaks are not supported")
            checked[f"{group}.{keyword}"] = value
            continue
        if name not in tasks_mod.KNOWN:
            raise InvalidName(
                f"-var {name}: unknown placeholder ('ibmicli tasks --guide' lists names;"
                f" a parameter is GROUP.KEYWORD=VALUE)"
            )
        checked[name] = check_object(value, f"{{{name}}}") if name in OBJECT_NAMES else value
    return checked


def _refuse_without_source(task: Task, wanted: set[str]) -> None:
    """Refuse tasks requiring a source when none is supplied."""
    needed = sorted(wanted & tasks_mod.SOURCE)
    if not needed:
        return
    raise InvalidName(
        f"task '{task.name}' requires a source: supply -src FILE\n"
        f"       required by placeholders "
        + ", ".join(f"{{{holder}}}" for holder in needed)
    )


def _env(cfg: Config, app: prj.App | None) -> Env | None:
    """App environment, or None.

    Using the active environment as a fallback could compile with another
    application's library list. _refuse_missing explains required values.
    """
    if app is not None and app.env:
        return cfg.named_env(app.env)
    # Outside a configured app environment, require explicit -var env=NAME.
    # No active-environment fallback is allowed.
    # _refuse_missing reports the missing value if needed.
    return None


def _refuse_missing(
    task: Task,
    raw: list[str],
    holders: list[str],
    values: dict[str, Any],
    env: Env | None,
    project: prj.Project | None,
    app: prj.App | None,
    start: Path,
) -> None:
    """Report all missing values before execution.

    Values must come from -proj or -var. env is also required for CL when
    task.env is true, even if no placeholder names it.
    """
    missing = [holder for holder in holders if not values.get(holder)]
    cl_steps = any(tasks_mod.kind_of(step) in (CL, JOB) for step in raw)
    if env is None and task.env and cl_steps and "env" not in missing:
        missing.append("env")
    if not missing:
        return
    folder = start.resolve() if start.is_dir() else start.resolve().parent
    # List explicit required values first.
    # -proj is a shortcut only for files in declared apps;
    # putting it first would mislead users working outside the repository.
    why = ""
    if project is None:
        pass
    elif app is None:
        why = f"{values.get('file') or folder} is outside the apps in {project.path}"
    elif {"srclib", "srcfile"} & set(missing) and values.get("file"):
        why = f"{values['file']} is outside LIBRARY/SOURCEFILE in app {app.name}"
    elif env is not None and {"objlib", "curlib"} & set(missing):
        why = (f"environment '{env.name}' has no current library: "
               f"ibmicli env refresh {env.name}, or set objlib in {app.where}")
    else:
        why = f"{app.where} does not supply these values"
    # env= also supplies current library and object-library defaults,
    # so do not request them twice.
    ask = [h for h in missing if not ("env" in missing and h in ("objlib", "curlib"))]
    note = ("  (objlib and curlib come from the environment)"
            if len(ask) < len(missing) else "")
    raise ConfigError(
        f"task '{task.name}' is missing "
        + ", ".join(f"{{{holder}}}" for holder in missing)
        + (f"\n       {why}" if why else "")
        + "\n       supply them with: -var "
        + " ".join(f"{holder}=VALUE" for holder in ask)
        + note
        + (prj.PROJ_HINT if project is None else "")
    )


def _events(task: Task, values: dict[str, str]) -> tuple[str, str] | None:
    """Library and member of the event file read after a failed compilation.

    The task's 'eventf' when written, otherwise object library and name.
    Not read from the command text: a build program's OBJLIB or a CRT's OBJ
    can mean anything, and the task author knows where it compiles.
    """
    if task.eventf:
        library, _, name = _expand(task, task.eventf, values).partition("/")
        return check_object(library, "eventf library"), check_object(name, "eventf member")
    objlib, objname = values.get("objlib", ""), values.get("objname", "")
    return (objlib, objname.upper()) if objlib and objname else None


def _heading(name: str, env: Env | None, member: str, objlib: str, conn: str = "") -> str:
    """Heading containing available values only."""
    parts = [f"task {name}"]
    if conn:
        parts.append(f"conn {conn}")
    if env is not None:
        parts.append(f"env {env.name}")
    if member:
        parts.append(f"member {member}")
    line = "  ".join(parts)
    if objlib:
        line += f"  ->  {objlib}"
    return line


def _flatten(
    available: dict[str, Task], task: Task, chain: tuple[str, ...] = ()
) -> list[str]:
    """Flatten included tasks and report complete inclusion cycles."""
    if task.name in chain:
        chain_path = " -> ".join([*chain, task.name])
        raise ConfigError(f"task inclusion cycle: {chain_path}")

    steps: list[str] = []
    for step in task.steps:
        if tasks_mod.kind_of(step) != TASK:
            steps.append(step)
            continue
        wanted = tasks_mod.body(step)
        inner = available.get(wanted)
        if inner is None:
            raise ConfigError(
                f"task '{task.name}' includes missing 'task: {wanted}'\n"
                f"       available: {', '.join(available)}"
            )
        trouble = tasks_mod.problems(inner, known=set(available))
        if trouble:
            raise ConfigError(
                f"invalid task '{wanted}', included by '{task.name}':\n"
                "       " + "\n       ".join(trouble)
            )
        steps += _flatten(available, inner, (*chain, task.name))
    return steps


def task_params(
    available: dict[str, Task], task: Task, chain: tuple[str, ...] = ()
) -> tasks_mod.Groups:
    """Parameters of a task and of those it includes; the outer task wins.
    Cycles are already refused by _flatten."""
    found: tasks_mod.Groups = {}
    for step in task.steps:
        inner = available.get(tasks_mod.body(step)) if tasks_mod.kind_of(step) == TASK else None
        if inner is None or inner.name in (*chain, task.name):
            continue
        found = tasks_mod.merged(found, task_params(available, inner, (*chain, task.name)))
    return tasks_mod.merged(task.groups, found)


def _param_texts(groups: tasks_mod.Groups, chosen: dict[str, str]) -> tasks_mod.Groups:
    """Groups whose defaults are the values of this run, placeholders included."""
    return {
        group: {
            name: tasks_mod.Param(name, chosen.get(f"{group}.{name}", param.default or ""))
            for name, param in params.items()
        }
        for group, params in groups.items()
    }


def _holders(
    task: Task, raw: list[str], groups: tasks_mod.Groups, texts: tasks_mod.Groups
) -> list[str]:
    """Built-in placeholders used by steps, eventf and parameter values."""
    found: list[str] = []
    for step in [*raw, task.eventf]:
        for holder in tasks_mod.used(step):
            if holder not in tasks_mod.KNOWN and holder in groups:
                names = [n for p in texts[holder].values()
                         for n in tasks_mod.in_value(p.default or "")]
            else:
                names = [holder]
            found += [name for name in names if name not in found]
    return list(dict.fromkeys(found))


def _param_values(texts: tasks_mod.Groups, values: dict[str, str]) -> dict[str, str]:
    """Group -> its KEYWORD(value) texts; empty ones write nothing."""
    found: dict[str, str] = {}
    for group, params in texts.items():
        shown = []
        for name, param in params.items():
            value = tasks_mod.filled(param.default or "", values)
            if value:
                shown.append(f"{name}({value})")
        found[group] = " ".join(shown)
    return found


# Where the objects go: the window lets them change for one run.
TARGET = ("objlib", "objname")


def _params_dict(
    raw: list[str], groups: tasks_mod.Groups, values: dict[str, str]
) -> dict[str, Any]:
    """Parameters of the groups the steps use, in step order, and the steps
    for the preview, where only those groups and the target are left to fill."""
    names = list(dict.fromkeys(holder for step in raw for holder in tasks_mod.used(step)))
    return {
        # Object library and name, when the steps use them.
        "target": [{"name": name, "default": values.get(name, "")}
                   for name in TARGET if name in names],
        "groups": [
            {
                "name": group,
                "params": [
                    {
                        "name": param.name,
                        "default": tasks_mod.filled(param.default or "", values),
                        "values": [tasks_mod.filled(v, values) for v in param.values],
                    }
                    for param in groups[group].values()
                ],
            }
            for group in names if group in groups
        ],
        "steps": [_preview(step, groups, values) for step in raw],
        # For the placeholders inside parameter values.
        "values": {name: values[name] for name in tasks_mod.KNOWN if values.get(name)},
    }


def _current(
    cfg: Config, raw: list[str], groups: tasks_mod.Groups, values: dict[str, str]
) -> dict[str, Any]:
    """The object already in objlib/objname, and GROUP.KEYWORD -> its value
    where the run would give another one. Only for the groups of the steps
    that existing.GROUPS knows; without them nothing is read."""
    names = list(dict.fromkeys(holder for step in raw for holder in tasks_mod.used(step)))
    known = [group for group in names if group in groups and group in existing.GROUPS]
    target = f"{values.get('objlib', '')}/{values.get('objname', '')}"
    if not known or not all(values.get(name) for name in TARGET):
        return {"object": "", "type": "", "found": False, "values": {}}
    found: dict[str, str] = {}
    session = sessions.acquire(cfg)
    try:
        for group in known:
            kind, attributes = existing.GROUPS[group]
            # Only the keywords of the catalog have a field in the window.
            attributes = {k: a for k, a in attributes.items() if k in groups[group]}
            row = existing.read(session, values["objlib"], values["objname"], kind,
                                [column for column, _ in attributes.values()])
            if row is None:
                return {"object": target, "type": kind, "found": False, "values": {}}
            wanted = {k: tasks_mod.filled(p.default or "", values) for k, p in groups[group].items()}
            found.update({f"{group}.{k}": v
                          for k, v in existing.differences(attributes, row, wanted).items()})
    finally:
        sessions.release(session)
    return {"object": target, "type": kind, "found": True, "values": found}


def _preview(
    step: str, groups: tasks_mod.Groups, values: dict[str, str]
) -> list[dict[str, str]]:
    """Step as texts, parameter groups and target names, e.g. [{text}, {group}],
    as it would run."""
    kind = tasks_mod.kind_of(step)
    # The same words the run prints before a command.
    parts = [{"text": {tasks_mod.CLI: "ibmicli ", SH: "sh: "}.get(kind, "")}]
    for text, holder, _, _ in Formatter().parse(tasks_mod.body(step)):
        parts.append({"text": text})
        if holder and holder not in tasks_mod.KNOWN and holder in groups:
            parts.append({"group": holder})
        elif holder in TARGET:
            parts.append({"target": holder})
        elif holder:
            value = values.get(holder)
            shown = shlex.quote(value) if value and kind in QUOTED else value
            parts.append({"text": shown or f"{{{holder}}}"})
    return [part for part in parts if part.get("text") or "group" in part or "target" in part]


def _execute(
    cfg: Config,
    task: Task,
    env: Env | None,
    member: str,
    steps: list[tuple[str, bool, str]],
    dry_run: bool,
    verbose: bool,
    app: Any,
    source: Path | None = None,
    events: tuple[str, str] | None = None,
    project: prj.Project | None = None,
) -> int:
    # Pin one connection for the task unless the shell
    # already owns a shared connection.
    shared = not dry_run and not sessions.is_pinned()
    if shared:
        sessions.pin()
    try:
        # Steps 'ibmicli ...' load the configuration again: they stay on
        # the task's connection, not on the active one.
        with cfgmod.forcing(cfg.selected), \
                Runner(cfg, dry_run=dry_run, verbose=verbose, source=source, events=events,
                       project=project) as runner:
            # Set up immediately before the first CL, preserving step order.
            # A preceding deploy failure must not run environment setup
            # or touch IBM i unnecessarily.
            ready = False
            for kind, tolerant, step in steps:
                if kind in (CL, JOB) and not ready:
                    if not _setup_environment(runner, task, env, member):
                        return 1
                    ready = True
                if _step(runner, kind, step, dry_run, app):
                    continue
                if tolerant:
                    # 'job?:', 'sh?:', 'cl?:': the author accepted this failure.
                    output.message("[failed, ignored: the step is marked with '?']")
                    continue
                output.fail(f"{member + ': ' if member else ''}'{task.name}' stopped")
                return 1
    finally:
        if shared:
            sessions.unpin()

    output.ok(f"{member}  ->  {task.title}" if member else task.title)
    return 0


def _setup_environment(runner: Runner, task: Task, env: Env | None, member: str) -> bool:
    """Set up the environment before CL steps.

    Even fully qualified compilation commands need the library list for
    copies, DCLF and called programs; missing setup can cause SQL1002.
    """
    if not task.env or env is None:
        return True
    commands = env.commands
    if not commands:
        output.message(
            f"environment '{env.name}' has no setup: "
            "CL will use the default job library list"
        )
        return True
    # Use setup rather than run: only the FTP job preserves
    # the environment for subsequent commands.
    for command in commands:
        if not runner.setup(command):
            output.fail(f"{member + ': ' if member else ''}environment setup failed")
            return False
    return True


def _step(runner: Runner, kind: str, step: str, dry_run: bool, app: Any) -> bool:
    if kind == JOB:
        return runner.job(step).ok
    if kind == CL:
        return runner.run(step).ok
    if kind == SH:
        return _shell(step, dry_run)
    return _cli(step, dry_run, app)


def _shell(step: str, dry_run: bool) -> bool:
    """Run sh steps in the task working folder with unfiltered output.

    Dry-run never starts local scripts: they can change files just as remote
    CL commands can change IBM i state.
    """
    output.command(f"sh: {step}")
    if dry_run:
        return True
    # Flush before starting a subprocess with its own stdout buffer,
    # so redirected output cannot place the command announcement
    # after the response it describes.
    sys.stdout.flush()
    shell = os.environ.get("SHELL") or "/bin/sh"
    try:
        return subprocess.run(step, shell=True, executable=shell, check=False).returncode == 0
    except KeyboardInterrupt:
        print("^C")
        return False
    except OSError as exc:
        output.fail(f"local shell unavailable: {exc}")
        return False


def _cli(step: str, dry_run: bool, app: Any) -> bool:
    """Reenter the same Typer application for ibmicli steps.

    Dry-run prints without invoking it: some commands have no -n option.
    """
    output.command(f"ibmicli {step}")
    if dry_run:
        return True
    if app is None:  # Invalid internal call; the CLI always supplies its app.
        output.fail("cannot run 'ibmicli' step: application unavailable")
        return False

    try:
        args = shlex.split(step)
    except ValueError as exc:
        output.fail(f"cannot parse step: {exc}")
        return False

    try:
        # standalone_mode preserves command-line help and errors;
        # SystemExit becomes the step status.
        app(args=args, prog_name="ibmicli", standalone_mode=True)
    except SystemExit as exc:
        code = exc.code
        return code in (0, None)
    return True


# --- Placeholders ----------------------------------------------------------

def _values(
    cfg: Config,
    env: Env | None,
    source: str | None,
    member: str,
    ext: str,
    found: prj.Target | None,
    app: prj.App | None = None,
    library: str = "",
) -> dict[str, str]:
    """Available placeholder values; empty values matter only when a step uses them."""
    path = Path(source) if source is not None else None
    if app is None and found is not None:
        app = found.app
    return {
        "member": member,
        "file": source or "",
        "dir": str(path.parent) if path is not None else "",
        "name": path.name if path is not None else "",
        "ext": ext.lower(),
        "srctype": cfg.srctype_for(ext) if ext else "",
        "srcfile": found.srcfile if found else "",
        "env": env.name if env is not None else "",
        "objlib": prj.object_library(app, env),
        # Library folder in the app; empty outside it.
        "srclib": found.library if found else library,
        "curlib": env.curlib if env is not None else "",
    }


def _expand(
    task: Task, step: str, values: dict[str, str], params: dict[str, str] | None = None
) -> str:
    """Replace only the placeholders used by this step, refusing missing values.

    Parameters can be empty: they are not written.
    """
    params = params or {}
    for name in tasks_mod.used(step):
        if values.get(name) or name in params:
            continue
        raise InvalidName(f"task '{task.name}': {{{name}}} has no value")

    text = {key: value for key, value in values.items() if not key.startswith("_")}
    body = tasks_mod.body(step)
    if tasks_mod.kind_of(step) in QUOTED:
        # CLI and shell steps are split into arguments later.
        # Quote paths and other values containing spaces
        # before inserting them into the command text.
        return body.format(**{key: shlex.quote(value) for key, value in text.items()})
    return body.format(**{**params, **text}).strip()
