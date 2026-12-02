"""Prompt for and save one connection ([conns.NAME]) in global configuration.

Other connections, environments and tasks are kept as they are.
"""

from __future__ import annotations

from dataclasses import replace

import typer

from .. import config as cfgmod
from ..config import Config, Conn
from ..session import Session, SessionError
from . import conn as conn_cmd
from . import db as db_cmd
from . import debug as debug_cmd


def run(name: str | None = None, force: bool = False, test: bool = True) -> int:
    path = cfgmod.config_path()
    cfg: Config | None = None
    if path.is_file():
        try:
            # -conn does not apply here: this command chooses its own.
            with cfgmod.forcing(""):
                cfg = cfgmod.load()
        except cfgmod.ConfigError as exc:
            typer.echo(f"Current configuration unreadable: {str(exc).splitlines()[0]}", err=True)
            if not typer.confirm("Start a new configuration (environments and tasks are lost)?",
                                 default=False):
                return 1
    if cfg is None:
        cfg = Config(path=path)

    if not name:
        if cfg.conns:
            typer.echo(f"Existing connections: {', '.join(sorted(cfg.conns))}")
        name = typer.prompt(
            "Connection name", default=cfg.active_conn or (None if cfg.conns else "default")
        )
    name = conn_cmd.check_name(name)
    existing = cfg.conns.get(name)
    if existing and not force:
        typer.echo(f"Connection '{name}' already exists in {path}")
        if not typer.confirm(f"Replace the settings of '{name}'?", default=False):
            return 0

    typer.echo(f"IBM i connection '{name}' (saved only in this local configuration file).")
    host = typer.prompt("Hostname or IP", default=existing.host if existing else None).strip()
    user = typer.prompt("User", default=existing.user if existing else None).strip()
    password = _password(existing)
    ccsid = typer.prompt(
        "Override CCSID (empty = job default)",
        default=(existing.ccsid if existing and existing.ccsid else ""),
        show_default=bool(existing and existing.ccsid),
    ).strip()
    if existing:
        debug_host, debug_batch = _debug(existing.debug_host, existing.debug_batch, test)
    else:
        debug_host, debug_batch = _debug(*_proposals(cfg, host), test)
        if not debug_host:
            debug_batch = ""  # Skipped: a proposal is not saved unconfirmed.

    conn = Conn(name=name, host=host, user=user, password=password, ccsid=ccsid or None,
                debug_host=debug_host, debug_batch=debug_batch)
    # The test uses the new connection without touching the saved file.
    trial = replace(cfg, conns={**cfg.conns, name: conn}, selected=name, selected_by="")

    if test:
        typer.echo(f"Testing connection to {host}...")
        try:
            with Session(trial) as session:
                session.ftp  # Open and authenticate.
            typer.echo("Connection succeeded.")
        except SessionError as exc:
            typer.echo(f"Connection failed: {exc}", err=True)
            if not typer.confirm("Save anyway?", default=True):
                return 1
        _odbc(trial)

    first = not cfg.conns
    cfg.conns[name] = conn
    # The first connection becomes active; switching to another one is
    # always a choice, because every command then talks to that system.
    if cfg.active_conn not in cfg.conns or cfg.active_conn == name:
        cfg.active_conn = name
    elif typer.confirm(f"Use connection '{name}' now (active: '{cfg.active_conn}')?",
                       default=False):
        cfg.active_conn = name

    saved = cfgmod.save(cfg)
    typer.echo(f"Connection '{name}' saved to {saved} (mode 600); active: '{cfg.active_conn}'.")
    if not first:
        typer.echo("Switch with 'ibmicli conn use NAME'; list with 'ibmicli conn ls'.")
        return 0
    typer.echo("Commands now work from any folder:")
    typer.echo("  ibmicli deploy -lib MYAPP_SRC -file QRPGLESRC -src HELLO.sqlrpgle")
    typer.echo("Next: 'ibmicli env set NAME' for the environment library list, then")
    typer.echo("'ibmicli set-project MYAPP -proj ibmiproj.toml' to map an app.")
    if not cfg.tasks:
        typer.echo("")
        typer.echo("No tasks are configured; define the compilation steps you need.")
        typer.echo("See 'ibmicli tasks --guide' for step types and placeholders.")
    return 0


def _password(existing: Conn | None) -> str:
    """New password, or the current one kept with an empty answer."""
    keep = bool(existing and existing.password)
    while True:
        first = typer.prompt(
            "Password" + (" (Enter keeps the current one)" if keep else ""),
            hide_input=True, default="" if keep else None, show_default=False,
        )
        if not first and keep:
            return existing.password  # type: ignore[union-attr]
        if not first:
            continue
        if typer.prompt("Repeat for confirmation", hide_input=True) == first:
            return first
        typer.echo("Error: the two entered values do not match.", err=True)


def _odbc(cfg: Config) -> None:
    """Check ODBC during initial setup without blocking FTP usage.

    The IBM driver is installed separately; report missing components before
    the first query. All other CLI commands work without it.
    """
    typer.echo("Testing the database (ODBC, required by 'ibmicli db')...")
    if db_cmd.check(cfg) != 0:
        typer.echo("Without ODBC, all commands except 'ibmicli db' remain available.")
        typer.echo("After fixing the problem, run: ibmicli db --check")


def _proposals(cfg: Config, host: str) -> tuple[str, str]:
    """Debug answers to propose for a new connection.

    debug_host only from a connection to the same host: the same system has
    the same Debug Service, another one does not. debug_batch also from the
    active connection: the submission command rarely depends on the system.
    They are proposals, confirmed with Enter, never saved by themselves.
    """
    active = cfg.conns.get(cfg.active_conn)
    same = [conn for conn in cfg.conns.values() if conn.host.strip() == host]
    model = active if active in same else (same[0] if same else None)
    batch_from = model or active
    return (model.debug_host if model else "",
            batch_from.debug_batch if batch_from else "")


def _debug(old_host: str, old_batch: str, test: bool) -> tuple[str, str]:
    """Prompt for optional debug hostname and batch command during setup.

    Validate TLS immediately: an IP can appear to work for batch debugging
    but fail when the IBM extension verifies a SEP connection. An empty
    hostname skips debug configuration.
    """
    typer.echo("")
    typer.echo("VS Code debug (optional: press Enter with an empty value to skip).")
    typer.echo("Use the system HOSTNAME covered by the Debug Service certificate;")
    typer.echo("an IP address prevents service-entry-point attachment.")
    while True:
        host = typer.prompt(
            "Debug Service hostname", default=old_host, show_default=bool(old_host)
        ).strip()
        if not host:
            return "", old_batch
        if debug_cmd.is_ip(host):
            typer.echo(f"{host} is an IP address: supply a hostname, e.g. ibmi.example.com", err=True)
            continue
        if not test or _host_ok(host):
            break

    proposed = old_batch or debug_cmd.BATCH_EXAMPLE
    typer.echo("Command to submit the program for batch debugging,")
    typer.echo("using task placeholders ('ibmicli tasks --guide'). Enter accepts:")
    typer.echo(f"  {proposed}")
    while True:
        batch = typer.prompt("Batch command", default=proposed, show_default=False).strip()
        trouble = debug_cmd.batch_problems(batch)
        if not trouble:
            return host, batch
        for problem in trouble:
            typer.echo(f"Invalid: {problem}", err=True)


def _host_ok(host: str) -> bool:
    """Test the hostname and return whether to retain it."""
    typer.echo(f"Testing Debug Service at {host}:{debug_cmd.DEBUG_PORT}...")
    outcome, detail = debug_cmd.check_host(host)
    if outcome == debug_cmd.HOST_OK:
        typer.echo("Certificate verified.")
        return True
    if outcome == debug_cmd.HOST_CERTIFICATE:
        # The system replied, but its certificate does not cover this hostname.
        # Keeping it would prevent service-entry-point attachment.
        typer.echo(f"Certificate does not cover {host}: {detail}", err=True)
        return typer.confirm("Keep it anyway?", default=False)
    # An unreachable host can mean the local network is currently unavailable.
    typer.echo(f"Debug Service unreachable: {detail}", err=True)
    return typer.confirm("Keep it anyway?", default=True)
