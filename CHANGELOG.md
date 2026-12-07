# Changelog

Versions of ibmicli. The VS Code extension has the same version as the CLI,
and is updated with `ibmicli vscode install`.

## Unreleased

### Added

- **CL parameters in tasks, with a window in VS Code.** A `{crtpgm}` in a
  step becomes the parameters of `[params.crtpgm]` that have a value; tasks
  write only their own defaults. F6 opens a window to change them for that
  run, with the commands updated as you type, and `-var crtpgm.ACTGRP=*NEW`
  does the same from the command line. See
  [CL parameters](README.md#cl-parameters). Run `ibmicli vscode install` for
  the window.
- **Object destination in the window.** `{objname}` is the object name, the
  member unless changed; in F6 a DESTINATION group changes object library and
  name for one run (`-var objlib=LIB objname=NAME` from the command line).
  Tasks must write `{objlib}/{objname}` where they create objects, with
  `SRCMBR({member})` for the source. The event file is read from
  `{objlib}/{objname}`.
- **The window starts from the program already there.** For `crtpgm` and
  `crtsrvpgm`, the `ACTGRP`, `USRPRF`, `ALWUPD`, `ALWLIBUPD`, `STGMDL`,
  `ARGOPT` and `ALWRINZ` of the existing program fill the fields where the
  run would use another value, so rebuilding it keeps them (no more changing
  `ACTGRP` by hand each time). `ibmicli run TASK -src FILE --current` gives
  them as JSON. Run `ibmicli vscode install` for the window.
- **`db --write --sysrpyl`** for statements that send an inquiry message,
  such as `ALTER TABLE ... DROP COLUMN` (`CPA32B2`), which through ODBC
  ended with "Operation cancelled". Each statement runs with
  `INQMSGRPY(*SYSRPYL)`, so the system reply list answers, and the job gets
  its previous value back afterwards.

### Removed

- **`ask`**, replaced by the parameters: a task that still has it is listed
  with a warning and refused.

## 0.6.1 - 2026-11-30

### Fixed

- **Copybooks with fixed-format definitions** (D specifications): prototypes,
  data structures, variables and constants now resolve in completion, hover,
  go to definition and signatures.
- Fixed-format lines and `*` comments no longer hide the free-format
  declaration that follows them, in copybooks and in the open source: a
  `dcl-proc` below a `*` comment box was missing from the Outline and from
  the procedures offered by the debug commands.

## 0.6.0 - 2026-11-12

### Added

- **VS Code: run one task on another connection.** With more than one
  connection, each task in F6 has a server button, and **Ctrl+F6** does
  the same from the keyboard (in the editor: tasks, then connections;
  inside the F6 list: the highlighted task). Choose the connection and
  that run uses `ibmicli -conn NAME run ...`, which wins over the
  environment's own `conn`. Nothing is saved; the next run uses the usual
  connection. The shortcut is Ctrl plus `tasks_key`. See
  [VS Code](README.md#vs-code).

### Fixed

- `ibmicli vscode install` reported shortcut conflicts with the key of
  every system at once: on macOS an extension binding `ctrl+f6` only on
  Windows and Linux (`cmd+f6` on the Mac) was reported as a conflict.

## 0.5.0 - 2026-11-12

### Added

- **`ibmicli rm`: delete a member on IBM i and its local file** in one
  command (`-src FILE` or `-srcs FILE1,FILE2`, library and source file as in
  `deploy`). It asks for confirmation (`-f` skips it, and is required
  without a terminal); the member is deleted first, so if IBM i refuses the
  local file is kept. `-n` shows the plan. See [rm](README.md#rm).

## 0.4.0 - 2026-11-11

### Added

- **Several connections, and switching between them.** `config.toml` holds
  one `[conns.NAME]` table per IBM i system (host, user, password, CCSID,
  `debug_host`, `debug_batch`) and `conn = "NAME"` for the active one.
  `ibmicli set-conn NAME` creates or edits one and keeps the others (Enter
  keeps the current password); `ibmicli conn ls`, `conn use NAME`,
  `conn rename OLD NEW` and `conn rm NAME` manage them; `ibmicli -conn NAME
  COMMAND ...` uses another one for a single command. See
  [Connections](README.md#connections).
- **An environment can name its connection** with `conn = "NAME"` (asked
  by `env set` when there are several): commands working with that
  environment, and the files of apps that use it, talk to that system.
  Otherwise the active connection is used; `-conn` wins over both. A command
  touching files of apps on two different systems stops before doing
  anything; `status` compares each app on its own system.
- With more than one connection, commands say which system they connect to
  (on stderr), and the shell prompt, the task heading and the `db` prompt
  show it.
- **VS Code: the active connection in the status bar.** A click, or
  "switch connection" in F6, changes it with `ibmicli conn use`, so VS Code
  and the terminal always use the same system. Needs `ibmicli vscode install`.

### Changed

- A `config.toml` with `host`, `user` and `password` at the top still works,
  as one connection named `default`, and is rewritten as `[conns.default]`
  the next time a command saves it. `debug_host` and `debug_batch` now
  belong to the connection.
- `set-conn` for a new connection proposes the debug settings: `debug_host`
  from a connection to the same host (same system, same Debug Service),
  `debug_batch` from the active one. Enter accepts; skipping the host saves
  neither.
- `set-conn` on an unreadable configuration asks before starting a new one,
  instead of replacing it (and its environments and tasks) silently.

## 0.3.0 - 2026-11-09

### Added

- **Member text on deploy.** A `%TEXT description` comment in the first 20
  lines of a source (`// %TEXT CGI gestione codifica`, or `*`, `/* */`, `--`
  depending on the language) becomes the member text shown by PDM, and so
  the object text when the compile uses `TEXT(*SRCMBRTXT)`. `deploy -text`
  sets it for one file, `-text ''` blanks it. Sources without `%TEXT` keep
  the text their member has. See [deploy](README.md#deploy).
- **`ask`: values a task asks for when it starts.** A new optional task key,
  `ask = { actgrp = ["*NEW", "*CALLER"] }`, declares placeholders of the
  task's own and the values to propose. In VS Code, choosing the task in F6
  asks for each one (a proposed value or another typed in; the last answer
  comes first). From the command line they are `-var actgrp=VALUE`; without
  them the task stops and lists the proposals. A task that includes one
  with `ask` asks too. Two tasks, one with `ACTGRP({actgrp})` and `ask` and
  one without, keep "build as usual" and "build with a chosen value" apart.
  Needs `ibmicli vscode install`.
- `ibmicli tasks --json` lists each task's `ask`, included tasks too.

### Fixed

- **Rewriting tasks kept neither `eventf` nor `ask`.** `set-project` (and
  `set-conn` for `config.toml`) rewrote tasks without their `eventf`: a check
  task in QTEMP went back to reading errors from `{objlib}/{member}`.

## 0.2.0 - 2026-11-04

### Added

- **Check a source without deploying it.** A task can now compile the local
  source in QTEMP with the real compiler: the deployed member and your object
  library are not touched, and the module disappears when the connection
  closes. Errors appear on the lines of the local file, in the terminal and in
  the VS Code Problems panel.

  This is not a built-in command: it is a task you add to your `config.toml`
  or `ibmiproj.toml`, so you choose the library (QTEMP or a sandbox), the
  compile command and its options. The README has a complete example
  ([Checking a source without deploying it](README.md#checking-a-source-without-deploying-it)),
  and so does `ibmicli tasks --guide`. Once added, it appears in the F6 menu.

- **Steps that may fail: `job?:`, `cl?:`, `sh?:`.** A `?` before the colon
  lets the task go on when that step fails, for steps whose failure means
  "already done", such as `CRTSRCPF` of a file that already exists.

- **`cl:` prefix**, the same as an unprefixed CL step, written explicitly. It
  exists so that CL can be written as `cl?:` too.

- **`eventf`: where a task's compiler errors are read.** A new optional task
  key, `eventf = "LIBRARY/NAME"` with placeholders, says which
  `LIBRARY/EVFEVENT(NAME)` holds the errors. Without it, as before,
  `{objlib}/{member}`. A task that compiles elsewhere, such as the check in
  QTEMP, writes `eventf = "QTEMP/{member}"`. It works with any command, your
  own build programs included: ibmicli does not read the command.

### Changed

- **Errors after a `job:` step.** A failed compilation in a `job:` step now
  shows its errors from the event file; before, it only said that it failed.
  When there are none, it says where it looked.
- The task heading shows `-> LIBRARY` only when a step uses `{objlib}`.
- The task guide explains what `job:` does and when it is needed: QTEMP is
  per job, and a normal CL step runs in a child job with its own QTEMP.

Existing tasks work as before.

## 0.1.0 - 2026-10-26

First published version.
