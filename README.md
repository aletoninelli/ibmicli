# ibmicli

ibmicli is a Python CLI for working with IBM i source members as local files.
It downloads and uploads members over FTP, runs your own CL build commands, and
connects local RPG sources to VS Code. Install it once per machine and use it
from any folder.

- [Why ibmicli](#why-ibmicli)
- [How it fits together](#how-it-fits-together): connection, environments, project
- [Installation](#installation)
- [Getting started, step by step](#getting-started-step-by-step)
- [Configuration in detail](#configuration-in-detail)
- [Tasks and compiler errors](#tasks-and-compiler-errors)
- [VS Code](#vs-code)
- [Command reference](#command-reference)
- [Scope and limits](#scope-and-limits)
- [Common problems](#common-problems)

## Why ibmicli

ibmicli is for sources that live in QSYS members and are compiled from there.
It mirrors them as an ordinary local repository,
`APP/LIBRARY/SOURCEFILE/MEMBER.ext`, one file per member, under git, and makes
every operation a single command: pull, deploy, compile, compare, query. It
talks to IBM i over FTP: no SSH, nothing to install on the server, and the code
is compiled and run exactly as before.

Because sources are plain files in git, you also get branches, history, blame,
code review and full-text search across thousands of members.

### In VS Code

`ibmicli vscode install` builds and installs a VS Code extension from the CLI
itself, with no npm and no extra setup. It adds:

- **`/copy` and `/include` that work.** Ctrl+click or F12 opens the local
  file, even across apps and libraries. A copybook that is not local yet is
  downloaded on request into the right folder.
- **Completion, hover, go to definition and signatures** for RPG,
  following copies recursively, including copies with fixed-format
  definitions. Names containing `£` are supported.
- **Outline** of procedures, data structures and subroutines.
- **Compile with F6.** Your compile tasks run as VS Code tasks; compiler
  errors land in the Problems panel at the right line of your local file,
  even through SQL precompilation and inside copybooks.
- **Check without deploying**: a task of yours can compile the local source
  in QTEMP, leaving the deployed member and your objects untouched
  ([how](#checking-a-source-without-deploying-it)).
- **Compare with the server**, in VS Code's diff view, without writing files.
- **Run the SQL under the cursor** (read-only) and see the results beside the
  editor.
- **Debug** batch programs and service entry points through IBM's debug
  extension.
- **Build what changed**: git knows which members you touched; one command
  deploys and compiles exactly those.

### A CLI built for AI agents

An AI coding agent (Claude Code, Codex, Copilot...) cannot open a 5250 screen,
but it can read files, run commands and read their output. ibmicli turns every
IBM i action into exactly that:

| The agent wants to... | Command |
| --- | --- |
| Get the sources | `ibmicli pull -lib LIB -file QRPGLESRC -all` |
| Understand a program and its copybooks | `ibmicli copy -from FILE -all --json`, `ibmicli symbols FILE --json` |
| See what it changed compared with IBM i | `ibmicli diff FILE`, `ibmicli status` |
| Save the member | `ibmicli deploy -src FILE` |
| Compile and fix the errors | `ibmicli run compile -src FILE` prints `path:line:col` and the message |
| Look at the data | `ibmicli db "select ..." --json` |
| Test the SQL embedded in a program | `ibmicli db -from FILE -line N --var NAME=VALUE --json` |

What makes this safe and reliable for agents:

- **Output for programs.** `--json` writes only JSON to stdout. Exit codes are
  consistent: `0` done, `1` operation failed, `2` usage or configuration error.
- **Nothing is guessed.** Library, source file, environment and object library
  come from `ibmiproj.toml` or from explicit options. When something is
  missing, the error says what to supply.
- **Safe by default.** Every command that touches IBM i has `-n` (dry run).
  `db` is read-only unless `--write` is given, so you can allow `ibmicli db`
  freely and require confirmation for `db --write`, `deploy` and `run`.
  `rm` asks before deleting, and without a terminal refuses unless `-f`.

## How it fits together

There are three things to configure. Each lives in one place:

| What | Where | Written by | Scope |
| --- | --- | --- | --- |
| **Connections**: one per IBM i system, with host, user, password, CCSID | `~/.config/ibmicli/config.toml`, `[conns.NAME]` | `ibmicli set-conn NAME` | this machine, private (mode 600) |
| **Environments**: how to set up a library list | same file, `[envs.NAME]` | `ibmicli env set` | this machine |
| **Project**: which folders are apps, and which environment and object library each app uses | `ibmiproj.toml` at the repository root | `ibmicli set-project` | the repository, committed to git, no credentials |

Your sources sit in the repository with this layout:

```text
sources/                                    repository root
  ibmiproj.toml                             the project file
  MYAPP/                                    an app, declared in ibmiproj.toml
    MYAPP_SRC/                              source library
      QRPGLESRC/                            source file
        HELLO.sqlrpgle                      member HELLO, type SQLRPGLE
```

From a file path, ibmicli knows everything it needs to deploy, compile or
debug it:

```text
MYAPP / MYAPP_SRC / QRPGLESRC / HELLO.sqlrpgle
  │        │           │          └─ member HELLO, source type SQLRPGLE
  │        │           └─ source file QRPGLESRC
  │        └─ source library MYAPP_SRC
  └─ app MYAPP ── ibmiproj.toml ──> env = "dev", objlib = "MYAPP_OBJ"
                                      │
                    config.toml ──> [envs.dev] library list, current library
```

Two rules follow from this:

1. **Commands that use the project need `-proj PATH/TO/ibmiproj.toml`.** The
   CLI never searches for the file. VS Code finds it for you.
2. **Nothing is guessed.** If a file is not inside a declared app, you supply
   the values yourself (`-lib`/`-file`, or `-var` for tasks).

## Installation

Requires Python 3.11 or later and [uv](https://docs.astral.sh/uv/).

```sh
uv tool install git+https://github.com/aletoninelli/ibmicli.git
ibmicli --version
```

Make sure the uv tool directory, usually `~/.local/bin`, is in your PATH.

FTP needs nothing else. Only `db` (SQL) needs the **IBM i Access ODBC driver**,
installed separately; `ibmicli db --check` tells you what is missing and how
to install it on your system.

To update the CLI and its VS Code extension:

```sh
uv tool upgrade ibmicli
ibmicli vscode install
```

## Getting started, step by step

This walkthrough starts from nothing and ends with a program compiled from
VS Code. The example uses:

| | |
| --- | --- |
| Source library | `MYAPP_SRC` (source files `QRPGLESRC`, `QCPYSRC`) |
| Object library | `MYAPP_OBJ` |
| Environment program | `CALL TOOLS/ENVPGM` sets the library list (optional) |
| Repository folder | `~/sources` |

Replace them with your own names. Commands that change something accept `-n`
to show what they would do first.

### Step 1: connect to IBM i

```sh
ibmicli set-conn dev
```

It asks for host, user and password (plus optional CCSID and debug settings,
which you can skip with Enter), tests the FTP connection, and saves
`~/.config/ibmicli/config.toml`. You do this once per machine and system: the
name (`dev` here) is yours to choose, and other systems are added the same way
(see [Connections](#connections)).

### Step 2: create an environment

An environment says **how to set up the library list** of the job that
compiles your code. Create one called `dev`:

```sh
ibmicli env set dev
```

It asks which of two ways you use:

- **`cl`**: you already have a program or command that sets up the library
  list (for example `CALL TOOLS/ENVPGM`). Type it; ibmicli runs it on IBM i
  and reads back the resulting current library and library list.
- **`list`**: you type the current library and the library list yourself.

```text
$ ibmicli env set dev
New environment 'dev'. How is the library list set?
  cl     with your CL commands, e.g. CALL of an environment program:
         ibmicli reads the resulting library list from IBM i
  list   by supplying current library and user library list
Mode (cl/list) [cl]: cl
Environment setup CL, one command per line; an empty line ends the list.
  CL 1: CALL TOOLS/ENVPGM
  CL 2:
testing environment 'dev' on 10.0.0.5
OK    environment 'dev': current library MYAPP_OBJ, 3 user libraries
OK    environment 'dev' saved to /Users/me/.config/ibmicli/config.toml
```

Check it with `ibmicli env ls`. If you later change the environment program
on IBM i, run `ibmicli env refresh dev`.

### Step 3: create the project

Create the repository folder and declare the app. This writes `ibmiproj.toml`;
it does not create any other folder.

```sh
mkdir ~/sources
cd ~/sources
git init
ibmicli set-project MYAPP -env dev -objlib MYAPP_OBJ -proj ibmiproj.toml
```

The file now contains:

```toml
[apps.MYAPP]
env = "dev"
objlib = "MYAPP_OBJ"
```

`objlib` is where programs are created. With `-objlib -` (empty) the
environment's current library is used.

### Step 4: download the sources

See what is in the library:

```sh
ibmicli list -lib MYAPP_SRC -f '*ALL'
```

Then download from **inside the app folder**. That is how pull knows the files
belong to `MYAPP`; run from the repository root, it would put them in
`~/sources/MYAPP_SRC/...` instead.

```sh
mkdir MYAPP
cd MYAPP
ibmicli pull -lib MYAPP_SRC -file QRPGLESRC -all -proj ../ibmiproj.toml
ibmicli pull -lib MYAPP_SRC -file QCPYSRC -all -proj ../ibmiproj.toml
cd ..
```

```text
folder /Users/me/sources/MYAPP/MYAPP_SRC/QRPGLESRC
OK    MYAPP_SRC/QRPGLESRC(HELLO)  ->  /Users/me/sources/MYAPP/MYAPP_SRC/QRPGLESRC/HELLO.sqlrpgle
...
```

If a program includes copybooks from other libraries, download them too. They
go into the folder where the compiler would find them:

```sh
ibmicli copy -from MYAPP/MYAPP_SRC/QRPGLESRC/HELLO.sqlrpgle -all -pull -proj ibmiproj.toml
```

Commit the result: `git add . && git commit -m "Sources from IBM i"`.

### Step 5: add a compile task

ibmicli has no built-in compile commands: you write them, as **tasks**. Add
this to `ibmiproj.toml`:

```toml
[tasks.compile]
label = "Upload and compile"
ext = ["sqlrpgle"]
env = true
steps = [
  "ibmicli deploy -src {file} -lib {srclib} -file {srcfile}",
  "CRTSQLRPGI OBJ({objlib}/{member}) SRCFILE({srclib}/{srcfile}) SRCMBR({member}) OBJTYPE(*PGM) OPTION(*EVENTF) DBGVIEW(*SOURCE)",
]
```

It uploads the file, sets up the `dev` environment (`env = true`), then
compiles. The `{...}` placeholders are filled from the file path and the
project. `OPTION(*EVENTF)` is what lets ibmicli show compiler errors at the
right line.

Check what it would do, without connecting:

```sh
ibmicli run compile -src MYAPP/MYAPP_SRC/QRPGLESRC/HELLO.sqlrpgle -proj ibmiproj.toml -n
```

```text
task compile  env dev  member HELLO  ->  MYAPP_OBJ
> ibmicli deploy -src MYAPP/MYAPP_SRC/QRPGLESRC/HELLO.sqlrpgle -lib MYAPP_SRC -file QRPGLESRC
> CALL TOOLS/ENVPGM
> CRTSQLRPGI OBJ(MYAPP_OBJ/HELLO) SRCFILE(MYAPP_SRC/QRPGLESRC) SRCMBR(HELLO) OBJTYPE(*PGM) OPTION(*EVENTF) DBGVIEW(*SOURCE)
OK    HELLO  ->  Upload and compile
```

### Step 6: edit, compare, compile

Edit `HELLO.sqlrpgle`, then see what changed compared with the member on IBM i
(`-` is IBM i, `+` is your file):

```sh
ibmicli diff MYAPP/MYAPP_SRC/QRPGLESRC/HELLO.sqlrpgle -proj ibmiproj.toml
```

Compile for real by dropping `-n`:

```sh
ibmicli run compile -src MYAPP/MYAPP_SRC/QRPGLESRC/HELLO.sqlrpgle -proj ibmiproj.toml
```

If the compiler finds errors, they are printed with their location in your
local file:

```text
MYAPP/MYAPP_SRC/QRPGLESRC/HELLO.sqlrpgle:42:9
  RNF7030 severe error (30)  The name or indicator WKTOT is not defined.
```

### Step 7: open it in VS Code

```sh
ibmicli vscode install
code ~/sources
```

Open the **repository root**, so the extension can find `ibmiproj.toml`.
Now in any source file:

- **F6** opens the menu: `compile`, compare with IBM i, run SQL, debug.
- **F12** on a `/copy` opens the copybook.
- Compiler errors appear in the **Problems** panel. They stay until the next
  compile; `clear problems` in the F6 menu removes them.

### Your daily routine

| To... | Run (or press F6 in VS Code) |
| --- | --- |
| Get the latest version of a member | `ibmicli pull -lib MYAPP_SRC -file QRPGLESRC -mbr HELLO -f -proj ../ibmiproj.toml` (from `MYAPP/`) |
| See every file that differs from IBM i | `ibmicli status -proj ibmiproj.toml` |
| Compile one file | `ibmicli run compile -src FILE -proj ibmiproj.toml` |
| Upload and compile everything changed since the last commit | `ibmicli deploy-build-changed -proj ibmiproj.toml -n`, then without `-n` |
| Query the database | `ibmicli db -proj ../ibmiproj.toml` (from `MYAPP/`) opens an `sql>` prompt with the app's library list |

## Configuration in detail

### The global file: `config.toml`

`~/.config/ibmicli/config.toml`, readable only by you. `set-conn` and `env set`
write it; you can also edit it. A complete example:

```toml
# Optional settings: always at the top, before any [table]
conn = "dev"                         # active connection (ibmicli conn use NAME)
remote_charset = "iso-8859-1"        # encoding of the bytes sent over FTP
tasks_key = "f6"                     # VS Code menu shortcut
env = "dev"                          # active environment, for db and the shell

# Connections, one per IBM i system (written by set-conn NAME)
[conns.dev]
host = "10.0.0.5"
user = "MYUSER"
password = "..."
ccsid = "1144"                       # optional, server CCSID
debug_host = "ibmi.example.com"      # see "debug"

[conns.prod]
host = "10.0.0.9"
user = "MYUSER"
password = "..."

# Environments (see below)
[envs.dev]
setup = ["CALL TOOLS/ENVPGM"]
curlib = "MYAPP_OBJ"
libl = ["MYAPP_SRC", "MYAPP_DAT", "TOOLS"]

# Tasks shared by every repository on this machine
[tasks.wrkactjob]
steps = ["WRKACTJOB"]
```

Top-level keys such as `conn` and `tasks_key` must come **before** the
first `[table]`: in TOML, a key written after `[envs.dev]` belongs to that
environment. `ibmicli config` shows the effective values (never the password).
A file written by an older version, with `host`, `user` and `password` at the
top, still works as one connection named `default`; the next command that
saves the file rewrites it as `[conns.default]` (`ibmicli conn rename default
dev` gives it a better name).

`XDG_CONFIG_HOME` moves the configuration directory; `IBMICLI_CONFIG` points
to a specific file, useful for tests.

### Connections

A connection is one IBM i system. You can have as many as you like (a
development and a production partition, or systems of different customers)
and switch between them:

| Command | Does |
| --- | --- |
| `ibmicli set-conn NAME` | create or edit a connection; the others are kept |
| `ibmicli conn ls` | show all connections (never the passwords) |
| `ibmicli conn use NAME` | choose the active connection |
| `ibmicli conn` | show the active connection |
| `ibmicli conn rename OLD NEW` / `conn rm NAME` | rename or remove one |
| `ibmicli -conn NAME COMMAND ...` | use another connection for one command only |

**Which connection is used**, from the strongest:

1. `-conn NAME`, written **before** the command (`ibmicli -conn prod deploy ...`).
2. The environment's `conn`, if it has one (see below): every command that
   works with that environment talks to that system.
3. The active connection (`conn use`). In VS Code it is shown in the status
   bar; a click changes it, for VS Code and the terminal alike.

In VS Code, F6 can run one task with `-conn` (see [VS Code](#vs-code)).

```toml
[envs.prodapp]
conn = "prod"                        # this environment always uses prod
curlib = "MYAPP_OBJ"
libl = ["MYAPP_DAT"]
```

`env set` asks for it when there is more than one connection. With an
environment's `conn`, the files of an app follow it in `deploy`, `pull`,
`list`, `diff`, `status`, `run`, `debug`, `db` and `deploy-build-changed`; a
command touching files of apps on two different systems stops and asks to run
it once per connection (`status` instead compares each app on its own
system). With more than one connection, every command says which system it
connects to before touching it, the shell prompt shows it (`ibmicli
prod/prodapp>`), and so do the task heading and the `db` prompt.

### Environments

An environment describes one thing: the job's library list. There are two
ways to write one, and you choose per environment.

**With your own setup CL.** Use this if you already have an environment
program. You write `setup`; ibmicli runs it, reads the result and writes
`curlib` and `libl` for you:

```toml
[envs.dev]
setup = ["CALL TOOLS/ENVPGM"]        # you write this
curlib = "MYAPP_OBJ"                 # ibmicli writes these two
libl = ["MYAPP_SRC", "MYAPP_DAT", "TOOLS"]
```

The saved list lets VS Code, debug and `-n` work without connecting. After
changing the environment program on IBM i, run `ibmicli env refresh dev` (or
`env refresh -all`).

**With an explicit list.** Leave out `setup` and write the list yourself;
ibmicli turns it into a `CHGLIBL`:

```toml
[envs.test]
curlib = "MYAPP_OBJ"
libl = ["MYAPP_SRC", "MYAPP_DAT"]
```

**Which environment is used:**

| Command | Environment |
| --- | --- |
| `run` (tasks), `debug`, `deploy-build-changed` | the app's `env` in `ibmiproj.toml`, or `-var env=NAME` |
| `db` | with `-proj`, the environment of the app you are in (or of the `-from` file); otherwise the active one |
| the interactive shell | the active one (`ibmicli env use NAME`) |
| `deploy`, `pull`, `list`, `show`, `diff` | none: they only transfer files |

The active environment is never used as a fallback for compiling: a task for a
file outside any app needs `-var env=NAME`.

The **current library** is the default object library, unless the app sets
`objlib`. An empty current library or QGPL is refused as an object library, to
avoid compiling there by mistake. `/copy` directives without a library search
the current library, then the library list in order, as the compiler does.

| Command | Does |
| --- | --- |
| `ibmicli env set NAME` | create or edit an environment (asks the questions shown in step 2, and its connection if you have several) |
| `ibmicli env ls` | show all environments and their libraries |
| `ibmicli env refresh NAME` / `-all` | re-read the library list from IBM i |
| `ibmicli env use NAME` | choose the active environment for `db` and the shell |
| `ibmicli env` | show the active environment |

### The project file: `ibmiproj.toml`

One file at the repository root, committed to git, with no credentials. It
contains:

```toml
# Apps: each one is a folder directly below the root
[apps.MYAPP]
env = "dev"                # environment from config.toml; "" = none
objlib = "MYAPP_OBJ"       # object library; "" = the environment's current library

[apps.SHARED]              # an app used only for reading (copybooks)
env = ""
objlib = ""

# Folder names that differ from IBM i names (optional)
[libraries]
SOURCES = "MYAPP_SRC"      # folder SOURCES is library MYAPP_SRC
[srcfile]
RPG = "QRPGLESRC"          # folder RPG is source file QRPGLESRC

# Repository tasks (optional), see "Tasks"
[tasks.compile]
steps = ["..."]
```

`ibmicli set-project` adds or changes an app without touching the rest
(handwritten comments are replaced):

```sh
ibmicli set-project MYAPP -env dev -objlib MYAPP_OBJ -proj ibmiproj.toml
ibmicli set-project SHARED -env - -objlib - -proj ibmiproj.toml   # '-' means empty
```

Things to know:

- **A folder is an app only if it is declared** in `[apps.NAME]`. Other folders
  (`docs/`...) are ignored, even if their subfolders look like IBM i names.
- **Folder names are IBM i names** by default. `[libraries]` and `[srcfile]`
  map exceptions for all apps; `[apps.NAME.libraries]` and
  `[apps.NAME.srcfile]` do the same for one app and win over the global ones.
- **Allowed keys in `[apps.NAME]`** are `env`, `objlib`, `srclib`,
  `libraries`, `srcfile`. Anything else is an error, so a typo cannot silently
  send a file to the wrong place.
- Folder names with spaces or symbols must be quoted: `[apps."MY APP"]`.

#### Apps with a single source library

If an app uses only one source library, you can drop the library folder level
with `srclib`:

```text
sources/
  ibmiproj.toml
  api/
    src/                   source file QRPGLESRC (mapped below)
      GIRI.sqlrpgle        member API_SRC/QRPGLESRC(GIRI)
```

```toml
[apps.api]
env = "api"
objlib = ""
srclib = "API_SRC"

[apps.api.srcfile]
src = "QRPGLESRC"
```

The folder after the app is the source file, and the library is always
`srclib`. A `/copy` to another library (say `CGIDEV2/QRPGLESRC,X`) then needs
its own app: `ibmicli set-project CGIDEV2 -env - -srclib CGIDEV2 -proj
ibmiproj.toml`. `-srclib -` turns the app back into one with library folders.

### When `-proj` is needed

`-proj` always names the file, not its folder (`-proj ../ibmiproj.toml` when
you are inside an app). VS Code finds it by walking up from the open file to
the workspace root.

| Command | Without `-proj` | With `-proj` |
| --- | --- | --- |
| `deploy`, `rm` | `-lib` and `-file` required | taken from the file's path |
| `pull` | downloads to `./LIBRARY/SOURCEFILE` | inside an app folder: into the app, with its folder mappings |
| `list` | `-lib` and `-f` required | inside a source-file folder, both can be omitted |
| `diff` | `-lib` and `-file` required | taken from each file's path |
| `run`, `tasks` | global tasks only; values with `-var` | repository tasks too; values from the app |
| `copy`, `symbols` | no `/copy` resolution across apps | copybooks found in all apps |
| `db` | active environment, or `-lib` | inside an app folder, or with `-from`: the app's environment |
| `status`, `deploy-build-changed`, `debug` | not available | required |
| `show`, `env`, `conn`, `set-conn`, `config`, `vscode`, `shell` | no project needed | |

## Tasks and compiler errors

Tasks are your build and utility commands. They live only in your files:
`[tasks.NAME]` in `config.toml` (every repository) or in `ibmiproj.toml`
(this repository, wins on the same name). ibmicli ships none. Run one with
`ibmicli run NAME`; list them with `ibmicli tasks`; see the full syntax with
`ibmicli tasks --guide`.

```toml
[tasks.compile]
label = "Upload and compile"   # optional, shown in F6
ext = ["sqlrpgle"]             # extensions it applies to; [] = all
env = true                     # set up the environment before the first CL step
# eventf = "QTEMP/{member}"    # only if it compiles outside {objlib}: see below
# parameters of the CL commands, editable at each run: see "CL parameters"
steps = [
  "ibmicli deploy -src {file} -lib {srclib} -file {srcfile}",
  "CRTSQLRPGI OBJ({objlib}/{member}) SRCFILE({srclib}/{srcfile}) SRCMBR({member}) OBJTYPE(*PGM) OPTION(*EVENTF) DBGVIEW(*SOURCE)",
]
```

Editing a task needs no reinstall: the CLI and VS Code read it each time.

### Step types

| Step starts with | Runs | Use for |
| --- | --- | --- |
| `ibmicli ...` | the same CLI | deploy, pull |
| `sh: ...` | your local shell | `git`, scripts |
| `job: ...` | CL via RCMD in the FTP job; changes survive | `ADDLIBLE`, `OVRPRTF` that later steps need, anything in QTEMP |
| `task: NAME` | the steps of another task, inlined | reusing tasks |
| `cl: ...` or anything else | CL in a QShell child job, with messages | compiling |

An unprefixed `echo hello` is sent to IBM i as CL: use `sh:` for local
commands. Steps stop at the first failure, except those written with a `?`
before the colon: `job?:`, `cl?:`, `sh?:`.

Why two kinds of CL: a task uses one connection, that is one FTP job on
IBM i, and `ibmicli` steps such as deploy run inside it. A normal step runs in
a child job, which inherits the library list and returns full messages, but
has its own empty QTEMP, and whatever it changes (library list, overrides,
QTEMP) is lost when it ends. A `job:` step runs in the FTP job itself, so the
change lasts for the following steps, but only its result comes back, not its
messages.

Use `job:` when a step must see what an earlier step left in the job. A member
deployed to `QTEMP` is in the FTP job's QTEMP: a normal CL step cannot find
it, a `job:` step can. A failed `job:` compilation still shows its errors,
read from the event file.

### Steps that may fail: `?`

A `?` before the colon (`job?:`, `cl?:`, `sh?:`) lets the task go on when
that step fails. It does not change where the step runs, only what a failure
does. Use it when failing means "already done": the file to create already
exists, the object to delete is already gone.

The usual case is a source file in QTEMP. QTEMP belongs to the FTP job and is
empty when the connection opens. From the command line and from VS Code every
run opens its own connection, so `CRTSRCPF` always works. In the interactive
shell the connection stays open between commands: on the second run the file
is still there, `CRTSRCPF` fails with "already exists", and a plain `job:`
would stop the task before compiling. `job?:` keeps going.

### Where compiler errors are read

With `OPTION(*EVENTF)` the compiler writes its errors to `LIB/EVFEVENT`,
member `NAME`, where `LIB/NAME` is the object it creates. When a step fails,
ibmicli reads that member, so it has to know `LIB` and `NAME`. It does not
read them from the command: the task tells it.

- **By default** they are `{objlib}/{member}`: the object library and the
  source name. That fits every task that compiles into the object library,
  with a `CRT...` command or with your own build program that you call with
  `OBJLIB({objlib})`. Nothing to write.
- **A task that compiles anywhere else** says so with `eventf`, written as
  `LIBRARY/NAME` with placeholders:

  ```toml
  eventf = "QTEMP/{member}"      # the task compiles OBJ(QTEMP/{member})
  ```

If `eventf` is wrong, a failed compilation shows no errors, and a failed
`job:` step says where it looked: `[no new diagnostics in
API_OBJ/EVFEVENT(HELLO)]`. Like `ext` and `env`, `eventf` belongs to the task
you run, not to the tasks it includes. Errors in the compiled member always
point to the local `-src` file, whatever library it was compiled from.

### Checking a source without deploying it

You can check that a local source compiles, with the real compiler, without
replacing the deployed member and without creating objects in your object
library. The source is compiled as a copy in QTEMP, which disappears when the
connection closes.

**This is not a built-in command: it is a task you write yourself**, like
every compilation in ibmicli. Copy the example below into the `[tasks]` of
your `config.toml` (for all repositories) or of your `ibmiproj.toml` (for one),
and adapt it to your system. Once it is there, it appears in the VS Code menu
(F6) like any other task, and runs from the command line with:

```bash
ibmicli run check -src MYAPP/MYAPP_SRC/QRPGLESRC/HELLO.sqlrpgle -proj ibmiproj.toml
```

The task, for SQLRPGLE:

```toml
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
```

For CL, the same task with `ext = ["clle"]` and a module instead of a
program as the last step:

```toml
  "job: CRTCLMOD MODULE(QTEMP/{member}) SRCFILE(QTEMP/{srcfile}) SRCMBR({member}) OPTION(*EVENTF)",
```

What each step is for:

- `CRTSRCPF` creates the source file in QTEMP, which is empty at every new
  connection. It is needed: without it the FTP server creates a data file,
  not a source file, and the compilation fails. Give it the CCSID of your
  real source files, or accented letters and symbols change, and a record
  length at least as long as theirs, or long lines are cut. `CRTDUPOBJ` of the
  real file would copy both, but needs `*OBJMGT` authority on it. The `?`
  covers the interactive shell, where the file is still there on the second
  run (see [Steps that may fail](#steps-that-may-fail-)).
- The deploy sends the local file to QTEMP, not to your source library.
- The compilation is a `job:` step so it runs in the FTP job and sees its
  QTEMP. Its errors appear on the lines of your local file, in the terminal
  and in the VS Code Problems panel.
- `env = true` sets up the library list, which the compiler needs for
  `/copy` members, tables and called programs.
- `eventf` tells ibmicli that the errors are in `QTEMP/EVFEVENT`, where this
  compilation writes them, and not in your object library (see
  [Where compiler errors are read](#where-compiler-errors-are-read)).

You will not see these objects from a 5250 session: each job has its own
QTEMP, and this one disappears as soon as the task ends.

A sandbox library works too. Every job sees it, so the compilation can be
normal CL and returns full messages; create its source file once:

```toml
eventf = "MYSANDBOX/{member}"
steps = [
  "ibmicli deploy -src {file} -lib MYSANDBOX -file QSRC",
  "CRTSQLRPGI OBJ(MYSANDBOX/{member}) SRCFILE(MYSANDBOX/QSRC) SRCMBR({member}) OBJTYPE(*MODULE) OPTION(*EVENTF)",
]
```

`/copy` members come from IBM i, as in any compilation: a `/copy` changed
locally and not deployed is checked in its remote version.

### Placeholders

| Placeholder | Value |
| --- | --- |
| `{member}` | member name, uppercase, no extension |
| `{file}` | local path as given with `-src` |
| `{dir}`, `{name}`, `{ext}` | local folder, file name, extension (lowercase) |
| `{srctype}` | source type from the extension |
| `{srclib}`, `{srcfile}` | source library and source file from the path |
| `{env}` | the app's environment |
| `{objlib}` | the app's object library, otherwise the current library |
| `{objname}` | object name: the member, unless changed with `-var objname=` or in the F6 window |
| `{curlib}` | the environment's current library |

`-var NAME=VALUE` overrides any of them, and several pairs can follow one
`-var`: `-var srclib=MYAPP_SRC srcfile=QRPGLESRC env=dev`. `env=NAME` also
selects the environment. A task that uses no source placeholder needs no
`-src`. A nested `ibmicli` step receives neither `-proj` nor `-var`, which is
why the deploy step above passes `-lib {srclib} -file {srcfile}`.

### CL parameters

Parameters that change from one run to another need no task of their own.
A group holds the parameters of a command, and its placeholder in a step
becomes those that have a value:

```toml
[params.crtpgm]                  # shared by every task
ACTGRP = ["{member}", "*CALLER", "*NEW"]                  # values proposed
USRPRF = ["*USER", "*OWNER"]
REPLACE = { default = "*YES", values = ["*YES", "*NO"] }  # default and values

[tasks.buildcl]
ext = ["clle"]
env = true
steps = [
  "CRTCLMOD MODULE({objlib}/{objname}) SRCFILE({srclib}/{srcfile}) SRCMBR({member}) OPTION(*EVENTF)",
  "CRTPGM PGM({objlib}/{objname}) MODULE({objlib}/{objname}) {crtpgm}",
]

[tasks.buildcl.params.crtpgm]    # what is different in this task
ACTGRP = "{member}"              # default only
```

- **In VS Code**, choosing the task in F6 opens a window with one field per
  parameter, already holding the values of this run. Enter runs, Esc
  cancels. An empty field leaves the parameter out: the IBM default applies.
  Click a field, or press the down arrow, for the proposed values; any other
  can be typed. Shift+click adds a value to those there, for `OPTION`. Below
  the fields, the commands of the task change as you type. When the steps
  use `{objlib}` or `{objname}`, a DESTINATION group on top changes the
  object library and name for this run only (empty: the default one).
- **The object already there** fills the window too, so rebuilding it does
  not lose what it had: for the groups `crtpgm` and `crtsrvpgm`, the
  `ACTGRP`, `USRPRF`, `ALWUPD`, `ALWLIBUPD`, `STGMDL`, `ARGOPT` and `ALWRINZ`
  of the program in the destination go in the fields where the run would
  give another value (the task's, or the IBM default when empty). They show
  as changes, in bold, and the header says which object was read; fields
  already touched stay as they are. Module options (`DBGVIEW`, `COMMIT`...)
  are not read: the program keeps only part of them, and `SET OPTION` in the
  source wins anyway. `ibmicli run TASK -src FILE --current` gives the same
  values as JSON.
- **From the command line**, and in `deploy-build-changed`, there is no
  window: the defaults apply, or `-var GROUP.KEYWORD=VALUE`
  (`-var crtpgm.ACTGRP=*NEW "crtpgm.USRPRF=*OWNER"`). An empty value leaves
  the parameter out. The destination is `-var objlib=LIB objname=NAME`.
- `CRTPGM` and `CRTSRVPGM` with `REPLACE(*YES)` ignore `USRPRF` and `AUT`
  when the object exists and keep its old ones: a changed `USRPRF` counts for
  new objects only.
- A task that includes another (`task: buildcl`) has its parameters, and its
  own defaults win. Values can use the placeholders above. Parameters work
  only in CL steps, and cannot contain double quotes.
- To add a parameter, write its line in `[params.GROUP]` of `config.toml`.

### Compiler errors

With `OPTION(*EVENTF)`, the compiler writes its errors to
`OBJLIB/EVFEVENT(MEMBER)`, or where the task's `eventf` says. ibmicli reads them and maps each one back to your
local file, line and column, including inside copybooks and through SQL
precompilation. The terminal and the VS Code Problems panel can open the
location. A copybook that is not local is shown by its IBM i name.

Do not add another `OPTION(...)` inside `COMPILEOPT` of `CRTSQLRPGI`: the
duplicate parameter stops the RPG compiler (`CPD0042`).

### Building what changed

`deploy-build-changed` uploads and compiles the files git sees as changed. It
needs a task for each source file, in `config.toml`:

```toml
[deploy-build-changed]
QRPGLESRC = { pgm = "buildpgm", srv = "buildsrv" }   # NOMAIN -> srv, otherwise pgm
QCLLESRC = "buildcl"
```

These tasks should compile only (no deploy step): the command uploads
everything first, then builds service programs, then programs. It assumes one
module per object and does not follow dependencies: a changed copybook does
not rebuild the programs that include it.

## VS Code

```sh
ibmicli vscode install
```

Then reload VS Code and **open the repository root**. The extension needs no
npm and finds `ibmiproj.toml` by itself.

- **F6** lists the tasks for the current file, compare with IBM i, run SQL,
  debug, and project-wide deploy/build (which asks for confirmation).
- **The status bar** shows the active connection; a click (or "switch
  connection" in F6) changes it with `ibmicli conn use`, so the terminal
  follows. Environments with their own `conn` keep it.
- **One task on another connection**: with more than one connection, each
  task in F6 has a server button; click it, choose the connection, and that
  run goes through `ibmicli -conn NAME run ...`, even when the app's
  environment names its own `conn`. From the keyboard, **Ctrl+F6**: in
  the editor it lists the tasks and then the connections; inside the F6
  list it does the same as the button on the highlighted task. Nothing is
  saved: the next F6 uses the usual connection.
- **Ctrl+click / F12** on a `/copy` opens it, offering to download it if
  missing.
- Completion, hover, go to definition, signatures and Outline cover RPG
  declarations, including those in copybooks.
- Compare and SQL results are shown in memory; no files are written.

The shortcut is `tasks_key` in `config.toml` (default `f6`; Ctrl plus the
same key runs a task on another connection, unless `tasks_key` already has
Ctrl); changing it needs
`ibmicli vscode install`, changing tasks does not. Set `ibmicli.executable` in
VS Code settings if the CLI is not found.

Companion extensions:

| Extension | Installed by | Purpose |
| --- | --- | --- |
| IBM i Languages (`barrettotte.ibmi-languages`) | `vscode install` | syntax coloring for RPGLE, CLLE, DDS, CL |
| IBM i Debug (`IBM.ibmidebug`) | `vscode install` | batch and service-entry-point debugging |
| RPGLE (`halcyontechltd.vscode-rpgle`) | `vscode install -extra` | linter and language tools, with its own Outline |
| Code for IBM i (`halcyontechltd.code-for-ibmi`) | `vscode install -extra` | browse remote libraries and members |

None of the optional ones is required. When the RPGLE extension is installed,
the ibmicli Outline turns itself off to avoid showing everything twice.

## Command reference

`ibmicli --help` and `ibmicli COMMAND --help` list every option. Exit codes:
`0` done, `1` operation failed, `2` usage or configuration error. With
`--json`, stdout contains only JSON and messages go to stderr. Examples below
assume the repository from the walkthrough; `-n` shows the plan without doing
anything.

### deploy

Upload local files to members. Choose one of `-src FILE`, `-srcs FILE1,FILE2`
or `-all` (files in the current folder). The member name is the file name
without extension, uppercase, at most ten characters; the source type is the
extension (`-t TYPE` overrides it). Existing members are overwritten.

```sh
ibmicli deploy -src MYAPP/MYAPP_SRC/QRPGLESRC/HELLO.sqlrpgle -proj ibmiproj.toml -n
ibmicli deploy -src HELLO.sqlrpgle -lib MYAPP_SRC -file QRPGLESRC -n
```

**Member text.** Write `%TEXT` and the description in a comment in the
first 20 lines of the source, in the comment syntax of its language; the
deploy sets it as the member text (the one PDM shows), and compiles with
`TEXT(*SRCMBRTXT)`, the default, pass it on to the object:

```
**FREE
// %TEXT CGI gestione codifica
```

```
      * %TEXT Codifica - lavori giornalieri
/* %TEXT Pulizia giornaliera */
-- %TEXT Vista ordini aperti
```

The text ends at the end of the line (a closing `*/` is dropped) and is cut
to 50 characters. `-text 'DESCRIPTION'` sets it for a single file instead of
`%TEXT`, and `-text ''` blanks it. Without either, the member text is left
as it is. `-n` shows the text that would be set.

### pull

Download members. Choose `-mbr`, `-mbrs A,B` or `-all` with `-lib`/`-file`, or
`-path LIBRARY/FILE,MEMBER` (the format printed by `list`). `-o FOLDER` sets
the destination; otherwise see [When `-proj` is needed](#when--proj-is-needed).
Existing files are skipped unless `-f`. Extensions come from `[pull_ext]` in
`config.toml` or from the source file name.

```sh
ibmicli pull -path MYAPP_SRC/QRPGLESRC,HELLO -n
ibmicli pull -lib MYAPP_SRC -file QRPGLESRC -all -proj ../ibmiproj.toml -n
```

### rm

Delete members on IBM i together with their local files. Choose `-src FILE`
or `-srcs FILE1,FILE2` (there is no `-all`); library, source file and
member are found as in `deploy`. It lists what it will delete and asks for
confirmation; `-f` skips the question, and is required without a terminal
(an AI agent, a script). The member goes first: if IBM i refuses it (for
example because it is in use), the local file is kept. A member that is not
on IBM i only removes the local file, and a local file that is already gone
only removes the member. `-n` shows the plan without connecting.

```sh
ibmicli rm -src MYAPP/MYAPP_SRC/QRPGLESRC/OLDPGM.sqlrpgle -proj ibmiproj.toml -n
ibmicli rm -srcs OLD1.rpgle,OLD2.rpgle -lib MYAPP_SRC -file QRPGLESRC
```

### list

List the members of a source file, or of every source file with `-f '*ALL'`.
One `LIBRARY/FILE,MEMBER` per line, ready for `pull -path` or `show`.

```sh
ibmicli list -lib MYAPP_SRC -f QRPGLESRC
ibmicli list -lib MYAPP_SRC -f '*ALL'
```

### show

Print members to stdout. `-edit vsc` or `-edit nano` opens a read-only
temporary copy.

```sh
ibmicli show MYAPP_SRC/QRPGLESRC,HELLO
ibmicli show 'MYAPP_SRC/QRPGLESRC(HELLO)' -edit vsc
```

### diff

Compare local files with their members, in memory, as a deploy would send
them (trailing blanks and empty final lines are ignored). `-` is IBM i, `+` is
local. `-U N` sets the context lines. Exit 1 if anything differs.

```sh
ibmicli diff MYAPP/MYAPP_SRC/QRPGLESRC/HELLO.sqlrpgle -proj ibmiproj.toml
```

### status

Compare every known source file below a folder (default: the current one)
with IBM i. Prints `DIFF` for changed files and `LOCAL` for files missing on
IBM i; `-remote` also lists members missing locally (`IBMI`), `-v` shows equal
files too. Requires `-proj`.

```sh
ibmicli status -proj ibmiproj.toml
ibmicli status MYAPP/MYAPP_SRC/QRPGLESRC -remote -proj ibmiproj.toml
```

### copy

Find the local file of a `/copy`, downloading it if needed. `-from SOURCE`
gives the context; `-all` handles every directive in it (add `-pull` to
download the missing ones); `-no-pull` only reads; `-open` opens the files in
VS Code.

```sh
ibmicli copy -from MYAPP/MYAPP_SRC/QRPGLESRC/HELLO.sqlrpgle -all -no-pull -proj ibmiproj.toml
ibmicli copy -from MYAPP/MYAPP_SRC/QRPGLESRC/HELLO.sqlrpgle -all -pull -proj ibmiproj.toml
```

### symbols

List RPG declarations, following copybooks. Fixed-format definitions (D
specifications) are read in copybooks only. `-local` excludes
copybooks, `-copies` shows only them, `-k KIND` filters by kind, `--stdin`
reads the source from stdin. Never transfers files.

```sh
ibmicli symbols MYAPP/MYAPP_SRC/QRPGLESRC/HELLO.sqlrpgle -proj ibmiproj.toml
```

### run and tasks

`run NAME` executes a task (see [Tasks](#tasks-and-compiler-errors)); `-v`
prints the full compiler listing. `tasks` lists them, `tasks NAME` shows the
steps, `tasks --guide` explains the syntax.

```sh
ibmicli tasks -proj ibmiproj.toml
ibmicli run compile -src MYAPP/MYAPP_SRC/QRPGLESRC/HELLO.sqlrpgle -proj ibmiproj.toml -n
ibmicli run compile -src HELLO.sqlrpgle -var srclib=MYAPP_SRC srcfile=QRPGLESRC env=dev -n
```

### deploy-build-changed

Upload and compile the files changed since the last commit (plus untracked
files) below the current folder. `--since REF` counts from the point where
the branch left `REF`. `--json` prints the plan without running it. Requires
`-proj` and the `[deploy-build-changed]` table described above.

```sh
ibmicli deploy-build-changed -proj ibmiproj.toml -n
ibmicli deploy-build-changed --since main -proj ibmiproj.toml -n
```

Until you commit, running it again uploads the same files again.

### debug

Prepare the settings to debug a program with IBM's extension; VS Code runs it
from F6. `-sep` prepares a service entry point instead of a batch job.
Requires `-proj`. Two keys of the connection (asked by `set-conn NAME`): that
of the app's environment if it names one, otherwise the active one.

- `debug_host`: the IBM i **host name** covered by its TLS certificate, not
  the IP address.
- `debug_batch`: the command that submits the program, for example
  `SBMJOB CMD(CALL PGM({objlib}/{member})) JOBQ(QSYS/QSYSNOMAX) CPYENVVAR(*YES)`.

Compile with `DBGVIEW(*SOURCE)` or `*ALL`.

```sh
ibmicli debug MYAPP/MYAPP_SRC/QRPGLESRC/HELLO.sqlrpgle -proj ibmiproj.toml
```

### db

Run SQL through ODBC. Without SQL text it opens an `sql>` prompt. The library
list is `-lib LIB1,LIB2` if given; with `-proj`, that of the app you are in
(or of the `-from` file); otherwise the active environment's.

```sh
ibmicli db "select * from customers fetch first 5 rows only"
cd MYAPP && ibmicli db -proj ../ibmiproj.toml
ibmicli db -from MYAPP/MYAPP_SRC/QRPGLESRC/HELLO.sqlrpgle -line 120 --var CUST="'C001'" -proj ibmiproj.toml
ibmicli db --check
```

- **Read-only by default.** `--write` allows changes, committed immediately.
  `--write --tx` uses a transaction: only typing `commit` at the prompt
  confirms; exiting, closing the terminal or losing the connection rolls back.
  Tables need journaling for `--tx` (`SQL7008` otherwise).
- **Inquiry messages**: some statements ask for confirmation, and through
  ODBC the answer is "cancel" (`DROP COLUMN`: `CPA32B2`, "Operation
  cancelled"). `--write --sysrpyl` lets the job answer from the system reply
  list for each statement (`CHGJOB INQMSGRPY(*SYSRPYL)`, then the previous
  value back). The message must be in the reply list (`WRKRPYLE`).
- **Output**: a table by default, `--json` (one line per statement) or
  `--csv`. `--out FILE` writes the result to a file. There is no row limit:
  add `fetch first N rows only`.
- **From a source**: `-from FILE -line N` takes the `exec sql` at that line,
  drops `INTO`, and replaces host variables with the `--var NAME=VALUE` values
  (written as SQL, quotes included).
- **At the prompt**: Enter adds a line; a final `;`, an empty line or
  Esc+Enter runs. Up recalls whole statements; TAB completes keywords and
  table names.

### set-conn, set-project, env, config

```sh
ibmicli set-conn prod            # create or edit a connection; --no-test skips the checks
ibmicli conn use prod            # see "Connections"
ibmicli set-project MYAPP -env dev -objlib MYAPP_OBJ -proj ibmiproj.toml
ibmicli env ls                   # see "Environments"
ibmicli config                   # effective settings, without the password
```

`set-conn` keeps your other connections, environments, tasks and settings
when it rewrites the file. On an existing connection, Enter at the password
prompt keeps the current password.

### vscode

```sh
ibmicli vscode install           # install or update the extension and its companions
ibmicli vscode install -extra    # also RPGLE and Code for IBM i
ibmicli vscode install -only     # only the ibmicli extension
ibmicli vscode status
ibmicli vscode uninstall         # removes only the ibmicli extension
```

### shell

`ibmicli` with no arguments opens an interactive shell: the same commands
without the `ibmicli` prefix, over a single FTP connection kept open until
you exit. The prompt shows the active environment. Unknown commands, pipes
and redirections go to your local shell.

## Scope and limits

FTP handles sources and CL; only `db` uses ODBC. ibmicli does not replace a
5250 session or the IBM debugger, and its RPG symbol reader is not a compiler.

ibmicli is young:

- It has been used on one system (IBM i 7.5) from macOS. Windows and Linux are
  untested, and there is no automated test suite yet.
- FTP is not encrypted (no FTPS), and the password is stored in plain text in
  `config.toml`, readable only by you.
- Uploads go through `remote_charset` (ISO-8859-1 by default). A character it
  cannot represent, such as `€`, becomes `?` and is reported.
- The configuration format is recent and may still change.

ibmicli does not write logs or diff files. Build output goes to the terminal;
comparisons stay in memory. The only files it writes are the sources you
download, its own configuration, the `sql>` history, and `db --out FILE`.

## Common problems

| Message or symptom | What to do |
| --- | --- |
| `configuration not found` | Run `ibmicli set-conn NAME` |
| `these files use different connections` | The files belong to apps whose environments name different systems: run the command once per connection, or choose one with `-conn NAME` |
| `missing library and source file` | Pass `-proj FILE` for a file inside an app, or `-lib`/`-file` |
| `task ... is missing {srclib}, ...` | Pass `-proj FILE`, or the values with `-var` |
| Pulled files end up outside the app | Run `pull` from inside the app folder |
| `unknown keys` in an app | Use only `env`, `objlib`, `srclib`, `libraries`, `srcfile` in `[apps.NAME]` |
| `environment ... does not exist` | Create it with `ibmicli env set NAME`, or fix the app's `env` |
| Unknown object library | Set `objlib` for the app, or `ibmicli env refresh NAME` |
| Copybook missing locally | `ibmicli copy -from FILE -all -pull -proj ibmiproj.toml` |
| Works in the terminal but not in VS Code | Open the repository root in VS Code |
| `driver ... is not installed` | Run `ibmicli db --check` and follow its instructions |
| `db is read-only` | Add `--write` (and `--tx` for a transaction) |
| `SQL7008` with `--tx` | Journal the table, or use `--write` without `--tx` |
| `Operation cancelled` with `--write` (`DROP COLUMN`) | Add `--sysrpyl` |
| Compiler errors without file and line | Add `OPTION(*EVENTF)` to the compile task |
| `CPD0042` before RPG compilation | Remove the extra `OPTION` from `COMPILEOPT` |
| Service entry point debug fails with a TLS error | Set `debug_host` to the host name, not the IP |
| F6 does something else | Resolve the conflict reported by `vscode install`, or change `tasks_key` |
| Accented characters or `£` arrive wrong | Check `ccsid` and `remote_charset` in `config.toml` |

## Development

```sh
uv sync                        # development environment in .venv
uv tool install --editable .   # the installed ibmicli uses this checkout
```

Python changes are active immediately. Run `./deploy-local` after changing
`pyproject.toml`, and `ibmicli vscode install` after changing the extension.

## License

MIT. See [LICENSE](LICENSE).
