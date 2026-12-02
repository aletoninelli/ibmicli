"""List, select, rename and remove connections ([conns.NAME]).

Connections are created and edited with set-conn NAME. The active one is
used unless -conn chooses another or an environment names its own.
Passwords are never displayed, in text or JSON.
"""

from __future__ import annotations

import contextlib
import json
import sys

import typer

from .. import config as cfgmod
from .. import output
from ..config import Config, ConfigError


def _users(cfg: Config, name: str) -> list[str]:
    """Environments tied to connection NAME."""
    return sorted(env.name for env in cfg.envs.values() if env.conn == name)


def _as_dict(cfg: Config) -> dict:
    return {
        "path": str(cfg.path),
        "active": cfg.active_conn,
        "conns": [
            {
                "name": name,
                "host": conn.host,
                "user": conn.user,
                "debug_host": conn.debug_host,
                "active": name == cfg.active_conn,
                "missing": conn.missing,
                "envs": _users(cfg, name),
            }
            for name, conn in sorted(cfg.conns.items())
        ],
    }


def show_active(cfg: Config, as_json: bool = False) -> int:
    if as_json:
        print(json.dumps(_as_dict(cfg), ensure_ascii=False))
        return 0
    if not cfg.conns:
        output.error("no connections defined; create one with: ibmicli set-conn NAME")
        return 1
    if cfg.active_conn not in cfg.conns:
        output.error("no active connection; available: " + ", ".join(sorted(cfg.conns))
                     + "\n       select one with: ibmicli conn use NAME")
        return 1
    output.info(f"{cfg.active_conn} (active)")
    show(cfg, cfg.active_conn)
    return 0


def list_conns(cfg: Config, as_json: bool = False) -> int:
    if as_json:
        return show_active(cfg, as_json=True)
    if not cfg.conns:
        output.error("no connections defined; create one with: ibmicli set-conn NAME")
        return 1
    names = sorted(cfg.conns)
    for index, name in enumerate(names):
        output.info(f"{name}{' (active)' if name == cfg.active_conn else ''}")
        show(cfg, name)
        if index < len(names) - 1:
            output.info("")
    return 0


def show(cfg: Config, name: str) -> None:
    conn = cfg.conns[name]
    typer.echo(f"  host        {conn.host or '-'}")
    typer.echo(f"  user        {conn.user or '-'}")
    typer.echo(f"  password    {'set' if conn.password else 'MISSING'}")
    if conn.ccsid:
        typer.echo(f"  ccsid       {conn.ccsid}")
    typer.echo(f"  debug_host  {conn.debug_host or '-'}")
    users = _users(cfg, name)
    if users:
        typer.echo(f"  used by     {', '.join(users)}  (environments with conn = \"{name}\")")
    if conn.missing:
        typer.echo(f"  incomplete: missing {', '.join(conn.missing)}; ibmicli set-conn {name}")


def use(cfg: Config, name: str | None, as_json: bool = False) -> int:
    """Select the active connection, or list choices when no name is supplied.

    With --json (VS Code) the result lines go to stderr and stdout carries
    the connections after the switch.
    """
    if as_json and name:
        with contextlib.redirect_stdout(sys.stderr):
            outcome = use(cfg, name)
        print(json.dumps(_as_dict(cfg), ensure_ascii=False))
        return outcome
    if not cfg.conns:
        output.error("no connections defined; create one with: ibmicli set-conn NAME")
        return 2
    if not name:
        typer.echo("Available connections:")
        for conn_name in sorted(cfg.conns):
            mark = "*" if conn_name == cfg.active_conn else " "
            typer.echo(f"  {mark} {conn_name}  ({cfg.conns[conn_name].host})")
        typer.echo("\nSelect one with: ibmicli conn use NAME")
        return 0
    conn = cfg.named_conn(name.strip())
    cfg.active_conn = conn.name
    cfgmod.save(cfg)
    output.ok(f"active connection: '{conn.name}' ({conn.host})")
    users = [env for env in cfg.envs.values() if env.conn and env.conn != conn.name]
    if users:
        # Not a mistake, but easy to forget when switching.
        output.message("environments with their own connection keep it: "
                       + ", ".join(f"{env.name} -> {env.conn}" for env in users))
    return 0


def remove(cfg: Config, name: str | None, force: bool = False) -> int:
    if not name:
        output.error("conn rm: supply the connection name")
        return 2
    conn = cfg.named_conn(name.strip())
    users = _users(cfg, conn.name)
    if users:
        raise ConfigError(
            f"connection '{conn.name}' is used by environments: {', '.join(users)}\n"
            f"       change them first with: ibmicli env set NAME"
        )
    if not force and not typer.confirm(
        f"Remove connection '{conn.name}' ({conn.host}) and its password?", default=False
    ):
        return 1
    del cfg.conns[conn.name]
    if cfg.active_conn == conn.name:
        cfg.active_conn = ""
    cfgmod.save(cfg)
    output.ok(f"connection '{conn.name}' removed")
    if not cfg.active_conn and len(cfg.conns) > 1:
        output.message("no active connection; select one with: ibmicli conn use NAME")
    return 0


def rename(cfg: Config, old: str | None, new: str | None) -> int:
    if not old or not new:
        output.error("conn rename: supply OLD and NEW names")
        return 2
    conn = cfg.named_conn(old.strip())
    new = check_name(new)
    if new in cfg.conns:
        raise ConfigError(f"connection '{new}' already exists")
    del cfg.conns[conn.name]
    conn.name = new
    cfg.conns[new] = conn
    if cfg.active_conn == old:
        cfg.active_conn = new
    for env in cfg.envs.values():
        if env.conn == old:
            env.conn = new
    cfgmod.save(cfg)
    output.ok(f"connection '{old}' renamed to '{new}'")
    return 0


def check_name(name: str) -> str:
    """Connection names are typed on the command line: letters, digits, _ . -"""
    name = name.strip()
    if not name or not all(char.isalnum() or char in "_.-" for char in name):
        raise ConfigError(
            f"invalid connection name '{name}': use letters, digits, '_', '.' or '-'"
        )
    return name
