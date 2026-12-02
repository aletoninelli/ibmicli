"""List configured tasks or describe one; supply the same filtered list to VS Code."""

from __future__ import annotations

import json
from pathlib import Path

from .. import output, project as prj, tasks as tasks_mod
from ..config import Config, ConfigError
from ..tasks import Task
from . import run as run_cmd


# The task guide lives with the CLI so it stays current
# after updates. Keeping the text together makes it easier
# to maintain without duplicated explanations.
GUIDE = """[tasks."NAME"]
label = "Menu label"              # optional
ext   = ["sqlrpgle"]              # [] accepts every extension
env   = true                      # set up before the first CL
steps = [ ... ]                   # executed in order
eventf = "QTEMP/{member}"         # optional: where compiler errors are read
params = { ... }                  # optional: CL parameters, see below

Steps stop at the first failure. Their prefixes select five kinds:

  ibmicli deploy -src {file}    a command in this CLI
  sh: ./script.sh {file}        a local shell command
  task: other-task              another task's steps, inserted here
  job: ADDLIBLE MYLIB           CL in the FTP job, which lasts for later steps
  CRTSQLRPGI OBJ(...)           CL in a separate QShell child job

An unprefixed step is CL ('cl:' says the same explicitly). 'echo hello' goes
to IBM i and fails with CPD0030; use 'sh: echo hello' to run it locally.

One task uses one connection, so one FTP job on IBM i. 'ibmicli' steps
(deploy, pull) and 'job:' steps run inside that job; a normal CL step starts
a child job through QShell and ends with it.

Normal CL inherits the FTP job library list, but has its own empty QTEMP
and does not inherit file overrides. Whatever it changes is lost when it
ends: an ADDLIBLE in a normal CL step disappears with that child job.

'job:' runs the CL in the FTP job itself, so library-list changes, overrides
and QTEMP objects last for the following steps. Use it when a step must see
what an earlier step left in the job: a member deployed to QTEMP is visible
only to 'job:' steps, not to normal CL. IBM i returns only success or
failure, without messages; a failed compilation still shows its event-file
errors.

A '?' before the colon lets the task go on when that step fails:

  job?: CRTSRCPF FILE(QTEMP/QRPGLESRC) RCDLEN(112)
  cl?:  DLTOBJ OBJ(MYLIB/OLD) OBJTYPE(*FILE)
  sh?:  rm -f build.log

'?' does not change where the step runs: 'job?:' is still the FTP job, and
'cl?:' a child job. It only changes what a failure does. Use it when the
failure means "already done": the file to create already exists, the object
to delete is already gone. ibmicli and task: steps have no '?' form.

Why CRTSRCPF in QTEMP needs it. QTEMP belongs to the FTP job and is empty
when the connection opens. From the command line and from VS Code every run
opens its own connection, so CRTSRCPF always works. In the interactive
shell (plain 'ibmicli') the connection stays open between commands: on the
second run the file is still in QTEMP, CRTSRCPF fails with "already exists",
and with a plain 'job:' the task would stop before compiling.

Compiler errors. A compilation with OPTION(*EVENTF) writes its errors to
LIBRARY/EVFEVENT(NAME), where LIBRARY and NAME are those of the object it
creates. When a CL or job: step fails, ibmicli reads that member and shows
the errors on the lines of the local -src file, in whatever library and
source file it was compiled.

ibmicli does not read the command to find LIBRARY and NAME: the task says
it with 'eventf = "LIBRARY/NAME"', placeholders allowed. Without it they
are {objlib}/{member}, which fits a compilation into the object library,
whether by CRT command or by your own build program with OBJLIB({objlib}).
A task that compiles anywhere else writes eventf:

  eventf = "QTEMP/{member}"       # compiles OBJ(QTEMP/{member})

Like ext and env, eventf belongs to the task you run: an included task's
eventf is not used. When nothing new is found, a failed job: step says
where it looked.

CL parameters: a group holds the parameters of a command. In a step its
placeholder becomes all those that have a value, as KEYWORD(value); an empty
one is not written, so the IBM default applies. [params.GROUP] in config.toml
is shared by every task, project ones included; [tasks.NAME.params.GROUP]
holds what is different in that task.

  [params.crtpgm]
  ACTGRP = ["{member}", "*CALLER", "*NEW"]              # values proposed
  USRPRF = ["*USER", "*OWNER"]
  DETAIL = "*BASIC"                                     # default value
  REPLACE = { default = "*YES", values = ["*YES", "*NO"] }

  [tasks."buildcl"]
  steps = [
    "CRTPGM PGM({objlib}/{member}) MODULE({objlib}/{member}) {crtpgm}",
  ]

  [tasks."buildcl".params.crtpgm]
  ACTGRP = "{member}"

In VS Code, choosing a task with parameters opens a window with one field
each, holding the values of this run, and shows the commands as they change:
Enter runs, Esc cancels. Only what is changed there differs from a run
without the window. From the command line
(and in deploy-build-changed) there is no window: the defaults apply, or
-var GROUP.KEYWORD=VALUE. Each one is a separate argument, its value can have
spaces, and an empty value leaves the parameter out.

  ibmicli run buildcl -src HELLO.clle -proj ibmiproj.toml -var crtpgm.ACTGRP=*NEW "crtpgm.USRPRF=*OWNER"

CRTPGM and CRTSRVPGM with REPLACE(*YES) ignore USRPRF and AUT when the object
exists and keep its old ones: a changed USRPRF counts for new objects only.

Values can use the built-in placeholders listed below. A task that includes
another (task:) has its parameters, and its own defaults win. Parameters work
only in CL steps. To add one, write its line in [params.GROUP].

Only tasks that use source placeholders require -src. Environment values
or env = true with CL require an environment. Standalone tasks can run as
'ibmicli run NAME' without a source or environment.

Values come from -proj FILE or -var NAME=VALUE. The project supplies the
source app environment, objlib (or environment current library) and the
LIBRARY/SOURCEFILE folders. Outside declared apps nothing is inferred.

  ibmicli run compile -src MYAPP/MYAPP_SRC/QRPGLESRC/HELLO.sqlrpgle -proj ibmiproj.toml -n

Explicit -var values always win. More pairs can follow one -var, or the
option can be repeated. env=NAME selects setup and current library as well.

  ibmicli run compile -src HELLO.sqlrpgle -var srclib=MYAPP_SRC srcfile=QRPGLESRC objlib=MYAPP_OBJ env=dev -n

An ibmicli step is a separate command: it does not inherit -proj or -var.
Write deploy as 'ibmicli deploy -src {file} -lib {srclib} -file {srcfile}'.
Included tasks are flattened before execution. They use the outer task's
source, environment and extension filter; dry-run shows the actual sequence.

Global tasks live in config.toml. Repository [tasks] in ibmiproj.toml apply
with -proj and override global tasks with the same name.
"""

# A complete compilation example to adapt.
EXAMPLE = """Example to copy and adapt:

  [tasks."compile"]
  label = "Compile SQLRPGLE module"
  ext   = ["sqlrpgle"]
  env   = true
  steps = [
    "ibmicli deploy -src {file} -lib {srclib} -file {srcfile}",
    "CRTSQLRPGI OBJ({objlib}/{member}) SRCFILE({srclib}/{srcfile}) SRCMBR({member}) OBJTYPE(*MODULE) OPTION(*EVENTF)",
  ]

{srclib} and {srcfile} come from the project source folders, or explicit
-var values. OPTION(*EVENTF) writes compiler diagnostics to the event file;
ibmicli maps them to file:line:column in the terminal and VS Code Problems.

Check the local source without deploying it: compile a copy in QTEMP.
The deployed member and the object library are not touched, and the module
disappears with the connection. The compilation is 'job:' so it sees the
FTP job's QTEMP. CRTSRCPF is needed: without it the FTP server creates a
data file, not a source file, and the compilation fails. Give it the CCSID
of your real source files (or accented letters and symbols change) and a
record length at least as long as theirs. CRTDUPOBJ of the real file would
copy both, but needs *OBJMGT authority on it.

  [tasks."check"]
  label  = "Check SQLRPGLE in QTEMP (no deploy)"
  ext    = ["sqlrpgle"]
  env    = true
  eventf = "QTEMP/{member}"
  steps  = [
    "job?: CRTSRCPF FILE(QTEMP/{srcfile}) RCDLEN(240) CCSID(280)",
    "ibmicli deploy -src {file} -lib QTEMP -file {srcfile}",
    "job: CRTSQLRPGI OBJ(QTEMP/{member}) SRCFILE(QTEMP/{srcfile}) SRCMBR({member}) OBJTYPE(*MODULE) OPTION(*EVENTF)",
  ]

eventf tells ibmicli that the errors are in QTEMP, where this compilation
writes them, not in the object library.

A sandbox library instead of QTEMP (create its source file once) is seen by
every job, so the compilation can be normal CL and returns full messages.
Write eventf = "MYSANDBOX/{member}":

    "ibmicli deploy -src {file} -lib MYSANDBOX -file QSRC",
    "CRTSQLRPGI OBJ(MYSANDBOX/{member}) SRCFILE(MYSANDBOX/QSRC) SRCMBR({member}) OBJTYPE(*MODULE) OPTION(*EVENTF)",

/copy members come from IBM i, as in any compilation: a /copy changed
locally and not deployed is checked in its remote version.
"""


def run(
    cfg: Config,
    name: str | None = None,
    ext: str | None = None,
    as_json: bool = False,
    guide: bool = False,
    project: prj.Project | None = None,
) -> int:
    """List global/project tasks, with project definitions taking precedence."""
    if guide:
        return _guide(cfg)

    available, where = prj.tasks_for(cfg, project)
    if name:
        found = [cfg.require_task(name, available)]
    else:
        found = [task for task in available.values() if ext is None or task.accepts(ext)]

    if as_json:
        print(
            json.dumps(
                {"tasks": [_as_dict(task, available) for task in found]}, ensure_ascii=False
            )
        )
        return 0

    if not found:
        if ext:
            output.error(f"no tasks for sources .{ext.lstrip('.').lower()}")
        else:
            output.error(
                f"no tasks defined in {cfg.path}\n"
                f"       define tasks there or in the explicit project;\n"
                f"       step types and placeholders are described by\n"
                f"       ibmicli tasks --guide"
            )
        return 1

    if name:
        _show(found[0], available, where)
    else:
        _table(found, available, where, cfg.path)
    return 0


def _guide(cfg: Config) -> int:
    """Current task syntax and placeholders, kept out of generated user configuration."""
    print(f"Define global tasks in {cfg.path}, repository tasks in {prj.PROJECT_FILE}.")
    print()
    print(GUIDE)
    print("Available step placeholders:")
    width = max(len(name) for name, _ in tasks_mod.PLACEHOLDERS)
    for name, what in tasks_mod.PLACEHOLDERS:
        print(f"  {{{name}}}{' ' * (width - len(name))}  {what}")
    print()
    print(EXAMPLE)
    return 0


def _as_dict(task: Task, available: dict[str, Task]) -> dict[str, object]:
    # Whether VS Code opens the parameter window before running.
    try:
        run_cmd._flatten(available, task)
        params = bool(run_cmd.task_params(available, task))
    except ConfigError:
        params = False  # a broken inclusion is already in problems
    return {
        "name": task.name,
        "label": task.title,
        "ext": list(task.ext),
        "steps": list(task.steps),
        "params": params,
        "problems": tasks_mod.problems(task, known=set(available)),
    }


def _table(
    found: list[Task], available: dict[str, Task], where: dict[str, Path], global_path: Path
) -> None:
    known = set(available)
    width = max(len(task.name) for task in found)
    for task in found:
        extensions = ", ".join(f".{e}" for e in task.ext) or "any file"
        local = "  (project)" if where[task.name] != global_path else ""
        print(f"{task.name:<{width}}  {extensions:<22}  {task.title}{local}")
        for trouble in tasks_mod.problems(task, known=known):
            print(f"{'':<{width}}  WARNING: {trouble}")
    print()
    print("Run with 'ibmicli run NAME'; inspect steps with 'ibmicli tasks NAME';")
    print("in VS Code, open the menu with F6.")


def _show(task: Task, available: dict[str, Task], where: dict[str, Path]) -> None:
    print(f"{task.name}: {task.title}")
    print(f"  extensions: {', '.join(f'.{e}' for e in task.ext) or 'any file'}")
    print(f"  environment:   {'yes' if task.env else 'no'}")
    if task.eventf:
        print(f"  eventf:        {task.eventf}")
    for group, params in run_cmd.task_params(available, task).items():
        print(f"  {group + ':':<14} " + " ".join(
            f"{p.name}({p.default})" if p.default else p.name for p in params.values()))
    print("  steps:")
    for step in task.steps:
        print(f"    {step}")
    for trouble in tasks_mod.problems(task, known=set(available)):
        print(f"  WARNING: {trouble}")
    print()
    print(f"run with: ibmicli run {task.name} -src FILE")
    print(f"edit in: {where[task.name]}")
