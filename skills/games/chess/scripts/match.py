#!/usr/bin/env python3
"""Prepare and run an isolated local Xiangqi demo."""
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import shlex
import shutil
import socket
import subprocess
from urllib.parse import urlencode
from uuid import uuid4

ROLES = ("referee", "red", "black")
BOARD = Path(__file__).resolve().parents[1] / "assets" / "board"


def name(value):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}", value):
        raise argparse.ArgumentTypeError("use 1–48 letters/digits, hyphens or underscores")
    return value


def model(value, auth):
    provider, sep, model_id = value.partition("/")
    if not sep or not re.fullmatch(r"[a-zA-Z0-9_.-]+", provider) or not re.fullmatch(r"[a-zA-Z0-9_.:/-]+", model_id):
        raise ValueError(f"provide the exact provider/model ID: {value!r}")
    return {"provider": provider, "modelId": model_id, "authMethod": auth}


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def prepare(args, run):
    paths = [BOARD / file for file in ("index.html", "app.js", "watch.html", "xiangqi.js", "LICENSE")]
    if not all(path.is_file() for path in paths):
        raise ValueError("board assets are incomplete")
    if not 0 <= args.port <= 65535:
        raise ValueError("port must be 0–65535")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", args.port))
        port = sock.getsockname()[1]
    red, black = model(args.red, args.red_auth), model(args.black, args.black_auth)
    referee = model(args.referee, args.referee_auth or args.red_auth) if args.referee else red
    models = {"red": red, "black": black, "referee": referee}
    base = f"http://127.0.0.1:{port}/"
    # Keep dates and matchup details in the run directory, not every TUI footer.
    group = args.group or f"xq-{uuid4().hex[:8]}"
    cfg = {"board_url": base + "?" + urlencode({"setup": args.setup, "red": red["modelId"], "black": black["modelId"]}),
           "watch_url": base + "watch.html", "port": port, "setup": args.setup, "models": models,
           "session": args.session or "chess", "window": group, "group": group}
    run.mkdir(parents=True, exist_ok=False)
    shutil.copytree(BOARD, run / "public")
    for role in ROLES:
        project = run / "sessions" / role / ".san"
        project.mkdir(parents=True)
        write_json(project / "providers.json", {"current": models[role]})
    write_json(run / "run.json", cfg)
    print(json.dumps({"run": str(run), **cfg}, ensure_ascii=False))


def serve(run, cfg):
    handler = partial(SimpleHTTPRequestHandler, directory=str(run / "public"))
    with ThreadingHTTPServer(("127.0.0.1", cfg["port"]), handler) as server:
        print(cfg["board_url"], flush=True)
        server.serve_forever()


def tmux_call(*args):
    return subprocess.check_output(["tmux", *args], text=True).strip()


def layout(run, cfg):
    session = cfg["session"]
    target = f"={session}:={cfg.get('window', 'match')}"
    rows = tmux_call("list-panes", "-t", target, "-F", "#{pane_id}\t#{pane_current_path}").splitlines()
    expected = [str(run / "sessions" / role) for role in ROLES]
    if [row.partition("\t")[2] for row in rows] != expected:
        raise ValueError("Match window does not contain this run's three role panes; leaving it unchanged")
    # Detached bootstrap dimensions must never become a fixed client viewport.
    for option, value in (("window-size", "latest"), ("main-pane-height", "35%"),
                          ("remain-on-exit", "on"), ("pane-border-status", "off"),
                          ("pane-border-style", "fg=colour239"), ("pane-active-border-style", "fg=colour245")):
        tmux_call("set-option", "-w", "-t", target, option, value)
    tmux_call("set-option", "-t", session, "status", "off")
    tmux_call("select-layout", "-t", target, "main-horizontal")
    size = tmux_call("display-message", "-p", "-t", target, "#{window_width}x#{window_height}")
    panes = dict(zip(ROLES, (row.partition("\t")[0] for row in rows)))
    return {"session": session, "window": cfg.get("window", "match"), "group": cfg["group"],
            "panes": panes, "size": size, "window_size": "latest"}


def tmux(run, cfg):
    session = cfg["session"]
    window = cfg.get("window", "match")
    exists = subprocess.run(["tmux", "has-session", "-t", f"={session}"],
                            stderr=subprocess.DEVNULL).returncode == 0
    windows = tmux_call("list-windows", "-t", f"={session}", "-F", "#{window_name}").splitlines() if exists else []
    reused = window in windows
    if not reused:
        san = shutil.which("san") or str(Path.home() / ".local/bin/san")
        if not Path(san).is_file():
            raise ValueError("San executable not found")
        pane_fmt = ("-P", "-F", "#{pane_id}")
        command = "exec " + shlex.quote(san)
        if exists:
            ref = tmux_call("new-window", "-d", "-t", f"{session}:", "-n", window, *pane_fmt,
                            "-c", str(run / "sessions/referee"), command)
        else:
            ref = tmux_call("new-session", "-d", "-s", session, "-n", window, "-x", "156", "-y", "42", *pane_fmt,
                            "-c", str(run / "sessions/referee"), command)
        red = tmux_call("split-window", "-d", "-h", *pane_fmt, "-t", ref, "-c", str(run / "sessions/red"), command)
        tmux_call("split-window", "-d", "-v", *pane_fmt, "-t", red, "-c", str(run / "sessions/black"), command)
    view = layout(run, cfg)
    tmux_call("select-window", "-t", f"={session}:={window}")
    print(json.dumps({**view, "reused": reused,
                      "board_url": cfg["board_url"], "watch_url": cfg["watch_url"]}, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(required=True, dest="action")
    p = sub.add_parser("prepare")
    p.add_argument("run", type=Path)
    for role in ("red", "black", "referee"):
        p.add_argument(f"--{role}", required=role != "referee")
        p.add_argument(f"--{role}-auth", choices=("subscription", "api_key"),
                       default=None if role == "referee" else "subscription")
    p.add_argument("--setup", choices=("standard", "endgame"), default="standard")
    p.add_argument("--port", type=int, default=0)
    p.add_argument("--session", type=name)
    p.add_argument("--group", type=name)
    for action in ("serve", "tmux", "layout"):
        sub.add_parser(action).add_argument("run", type=Path)
    args = parser.parse_args()
    run = args.run.expanduser().resolve()
    try:
        if args.action == "prepare":
            prepare(args, run)
        else:
            cfg = json.loads((run / "run.json").read_text(encoding="utf-8"))
            result = {"serve": serve, "tmux": tmux, "layout": layout}[args.action](run, cfg)
            if args.action == "layout":
                print(json.dumps(result, ensure_ascii=False))
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"{exc}\n")
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
