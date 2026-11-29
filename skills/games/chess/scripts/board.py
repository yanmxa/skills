#!/usr/bin/env python3
"""Bridge an existing Ego Xiangqi tab to a run directory (Python 3.8+, ego-browser)."""
import argparse
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import parse_qs, urlsplit


PREFIX = "XIANGQI_BRIDGE "
OPENINGS = {
    "standard": "rnbakabnr/9/1c5c1/p1p1p1p1p/9/9/P1P1P1P1P/1C5C1/9/RNBAKABNR r - - 0 1",
    "endgame": "4k4/9/R8/R3P4/9/9/9/9/9/3K5 r - - 0 1",
}
SCRIPT = r'''
async function run() {
  const entry = (await listTaskSpaces()).find(s => s.id === cfg.space);
  if (!entry || entry.ownership === "agentDelegatedToUser") {
    throw new Error("Board space missing or delegated to the user");
  }
  const task = entry.ownership === "user" ? await claimTaskSpace(cfg.space) : await taskSpace(cfg.space);
  const tabs = (await task.tabs()).filter(tab => tab.url === cfg.url);
  if (tabs.length !== 1) throw new Error("Expected exactly one tab with the configured board URL");
  const tab = tabs[0];
  const page = tab.label ? task.page(tab.label) : await task.adopt(tab.page);
  const inspect = (action) => page.evaluate(({ action, url, move, ledger, replay, opening, expected }) => {
    if (location.href !== url) throw new Error("Board URL changed");
    const get = id => document.getElementById(id);
    const button = square => document.querySelector(`button[data-square="${square}"]`);
    function state() {
      const { turn, result, reason } = get("status").dataset;
      const ply = Number(get("ply").textContent);
      const fen = get("position").textContent;
      if (!Number.isSafeInteger(ply) || ply < 0 || !fen || !["red", "black"].includes(turn)
          || !["in-progress", "red-wins", "black-wins", "draw"].includes(result)
          || typeof window.xiangqiLegalMoves !== "function") {
        throw new Error("Board rule state unavailable");
      }
      const { from, to } = get("last-move").dataset;
      return { ply, fen, turn, result, reason,
        check: !!document.querySelector("button[data-square].danger"),
        last_move: from ? `${from}->${to}` : null,
        legal_moves: result === "in-progress" ? window.xiangqiLegalMoves() : [] };
    }
    const before = state();
    function history(ply) {
      const moves = ["red", "black"].flatMap(side =>
        Array.from(get(`moves-${side}`).children, row => {
          const step = Number(row.firstElementChild.textContent);
          const text = row.querySelector("strong").textContent;
          const match = text.match(/([a-i][0-9])\s*→\s*([a-i][0-9])$/u);
          if (!match) throw new Error("Unrecognized board move history");
          return { step, side, from: match[1], to: match[2], text,
            status: row.querySelector("small")?.textContent ?? null };
        })).sort((a, b) => a.step - b.step);
      if (moves.length !== ply || moves.some((m, i) => m.step !== i + 1)) {
        throw new Error("Board move history does not match ply");
      }
      return moves;
    }
    const live = history(before.ply);
    const matches = (current, rows, entries) => {
      const last = entries.at(-1);
      return current.ply === entries.length && rows.length === entries.length &&
        current.fen === (last?.fen ?? opening) && current.result === (last?.result ?? "in-progress") &&
        current.reason === (last?.reason ?? "") &&
        current.last_move === (last ? `${last.from}->${last.to}` : null) &&
        rows.every((row, i) => ["step", "side", "from", "to"].every(key => row[key] === entries[i][key]));
    };
    const synced = matches(before, live, replay);
    if (action === "state") return { state: before, synced };
    if (!["restore", "reconcile"].includes(action) && !synced) {
      throw new Error(`Board and recorded game differ: live ply ${before.ply}, recorded ply ${ledger.ply}. Read state and restore a matching history before proceeding.`);
    }
    if (action === "mark") return { state: before };
    if (action === "checkpoint") return { state: before, moves: live };
    const data = { state: before };
    if (action === "reconcile") {
      if (!matches(before, live, [...replay, expected]) || before.check !== expected.check) {
        throw new Error("Pending move cannot be verified on this board; no moves made or recorded");
      }
    }
    if (action === "restore") {
      if (!matches(before, live, replay.slice(0, before.ply))) {
        throw new Error("Live board has unrecorded or different moves; refusing to replace it");
      }
      if (typeof window.xiangqiRestore !== "function") throw new Error("This board predates recovery support");
      window.xiangqiRestore(replay);
      data.state = state();
      if (!matches(data.state, history(data.state.ply), replay)) throw new Error("Restored board did not match the recorded game");
      data.previousPly = before.ply;
    }
    if (["preview", "move"].includes(action)) {
      if (before.ply !== move.ply - 1 || before.result !== "in-progress") {
        throw new Error(`Stale move or finished game: ply=${before.ply}, result=${before.result}`);
      }
      const from = button(move.from), to = button(move.to);
      if (!from || !to || from.dataset.color !== before.turn ||
          !before.legal_moves.includes(`${move.from}-${move.to}`)) {
        throw new Error("Not a legal move for the side to move");
      }
      const capture = to.dataset.color ? { side: to.dataset.color, piece: to.dataset.piece } : null;
      if (action === "preview") {
        // Compute the exact expected outcome without touching the live engine or UI.
        const trial = new Xiangqi();
        if (!trial.load(opening)) throw new Error("Cannot load the recorded opening");
        const side = () => trial.turn() === "r" ? "red" : "black";
        const outcome = () => {
          const lost = trial.in_checkmate() ? "checkmate" : trial.in_stalemate() ? "stalemate" : "";
          const reason = lost || (trial.in_draw() ? "draw" : "");
          return { reason, result: lost ? (side() === "red" ? "black-wins" : "red-wins") : reason || "in-progress" };
        };
        for (const entry of replay) {
          if (outcome().result !== "in-progress" || side() !== entry.side || !trial.move(entry) ||
              trial.fen() !== entry.fen || outcome().result !== entry.result || outcome().reason !== entry.reason) {
            throw new Error(`Cannot verify recorded ply ${entry.step}`);
          }
        }
        if (side() !== before.turn || !trial.move(move)) throw new Error("Cannot preview the requested move");
        return { expected: { step: move.ply, side: before.turn, from: move.from, to: move.to,
          fen: trial.fen(), ...outcome(), check: trial.in_check(), capture } };
      }
      if (before.turn !== expected.side || JSON.stringify(capture) !== JSON.stringify(expected.capture)) {
        throw new Error("Board changed since the move preview");
      }
      window.dispatchEvent(new CustomEvent("san:move-note", { detail: move }));
      if (from.getAttribute("aria-pressed") !== "true") from.click();
      to.click();
      data.state = state();
      if (!matches(data.state, history(data.state.ply), [...replay, expected]) || data.state.check !== expected.check) {
        throw new Error("Board did not verify the expected move outcome and history");
      }
    }
    try {
      const main = document.querySelector("main").cloneNode(true);
      main.querySelector(".controls")?.remove();
      main.querySelector("#feedback")?.remove();
      for (const b of main.querySelectorAll("button[data-square]")) {
        b.disabled = true;
        b.tabIndex = -1;
        b.setAttribute("aria-disabled", "true");
        b.setAttribute("aria-pressed", "false");
      }
      data.snapshot = { ply: data.state.ply, html: main.outerHTML };
    } catch (err) { data.publish_error = err.message; }
    return data;
  }, { action, url: cfg.url, move: cfg.move, ledger: cfg.ledger, replay: cfg.replay,
       opening: cfg.opening, expected: cfg.expected });
  if (!cfg.screenshot) return await inspect(cfg.action);
  const kind = cfg.action === "archive" ? "checkpoint" : "mark";
  const data = await inspect(kind);
  try {
    await page.screenshot({ path: cfg.screenshot });
    const after = await inspect(kind);
    if (JSON.stringify(after) !== JSON.stringify(data)) throw new Error("Position changed during screenshot");
  } catch (err) { data.screenshot_error = err.message; }
  return data;
}
try {
  console.log("XIANGQI_BRIDGE " + JSON.stringify({ ok: true, ...(await run()) }));
} catch (err) {
  console.log("XIANGQI_BRIDGE " + JSON.stringify({ ok: false, error: String(err.message || err) }));
}
'''


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def browser(cfg):
    ego = shutil.which("ego-browser") or shutil.which(str(Path.home() / ".local/bin/ego-browser"))
    if not ego:
        raise ValueError("ego-browser not found on PATH or in ~/.local/bin")
    try:
        proc = subprocess.run([ego, "nodejs"], input="const cfg = " + json.dumps(cfg) + ";\n" + SCRIPT,
                              capture_output=True, encoding="utf-8", timeout=40)
    except subprocess.TimeoutExpired:
        raise ValueError("Browser timed out; read state before attempting any move") from None
    # Native Ego versions may print console.log to either stream.
    records = [line[len(PREFIX):] for stream in (proc.stdout, proc.stderr)
               for line in stream.splitlines() if line.startswith(PREFIX)]
    if proc.returncode or len(records) != 1:
        raise ValueError("No verified browser response; read state before retrying. " + proc.stderr.strip()[-500:])
    data = json.loads(records[0])
    if data.get("ok") is not True:
        raise ValueError(data.get("error", "Browser operation failed"))
    return data


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def event(run, record):
    path = run / "events.jsonl"
    with path.open("a", encoding="utf-8") as log:
        log.write(encode(record) + "\n")
        log.flush()
        os.fsync(log.fileno())
    if record["type"] == "move-intent":
        # The first intent can also create the journal. Persist its directory entry before clicking.
        directory = os.open(run, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)


def prefix_digest(moves):
    return hashlib.sha256(encode(moves).encode("utf-8")).hexdigest()


def move_entry(row, step):
    coordinates = re.fullmatch(r"([a-i][0-9])->([a-i][0-9])", str(row.get("move", "")))
    if (type(row.get("step")) is not int or row["step"] != step
            or not coordinates or coordinates[1] == coordinates[2]
            or row.get("side") not in ("red", "black")
            or not all(isinstance(row.get(key), str) for key in ("fen", "result", "reason", "note"))
            or not row["fen"]):
        raise ValueError("Invalid or nonconsecutive move")
    return {**{key: row[key] for key in ("step", "side", "fen", "result", "reason", "note")},
            "from": coordinates[1], "to": coordinates[2]}


def read_journal(run):
    try:
        log = (run / "events.jsonl").open(encoding="utf-8")
    except FileNotFoundError:
        return [], None
    moves = []
    pending = None
    with log:
        for line_no, line in enumerate(log, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError:
                raise ValueError(f"Invalid JSON in events.jsonl at line {line_no}") from None
            if not isinstance(row, dict) or not isinstance(row.get("type"), str):
                raise ValueError(f"Invalid event at line {line_no}")
            try:
                if row["type"] == "move-intent":
                    intent = row.get("expected")
                    if (pending is not None or row.get("prefix") != prefix_digest(moves)
                            or not isinstance(intent, dict) or intent.get("type") != "move"
                            or type(intent.get("check")) is not bool or "capture" not in intent):
                        raise ValueError("Invalid or overlapping move intent")
                    move_entry(intent, len(moves) + 1)
                    pending = intent
                elif row["type"] == "move":
                    if pending is not None and row != pending:
                        raise ValueError("Move does not match its pending intent")
                    moves.append(move_entry(row, len(moves) + 1))
                    pending = None
            except ValueError as err:
                raise ValueError(f"{err} at line {line_no}") from None
    return moves, pending


def ledger_status(state, ledger, synced):
    if state["ply"] < ledger["ply"]:
        return "behind"
    if state["ply"] > ledger["ply"]:
        return "ahead"
    return "synced" if synced else "diverged"


def commit_move(run, data, expected):
    state = data["state"]
    fields = {"ply": "step", "last_move": "move", "fen": "fen", "result": "result",
              "reason": "reason", "check": "check"}
    if any(state[key] != expected[field] for key, field in fields.items()):
        raise ValueError("Browser response did not match the pending move")
    event(run, expected)


def publish(public, data):
    if "snapshot" not in data:
        raise ValueError(data.get("publish_error", "No board snapshot"))
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=public, delete=False) as tmp:
        path = Path(tmp.name)
        try:
            tmp.write(encode(data["snapshot"]) + "\n")
            tmp.close()
            path.replace(public / "watch-state.json")
        finally:
            if path.exists():
                path.unlink()
    return data["snapshot"]["ply"]


def checkpoint(run, cfg, meta, label):
    action = cfg["action"]
    with tempfile.TemporaryDirectory(prefix=".board-", dir=run) as staging:
        png = Path(staging) / "board.png"
        data = browser(dict(cfg, screenshot=str(png)))
        error = data.get("screenshot_error")
        if not error:
            if not png.is_file():
                error = "Browser did not save a screenshot"
            else:
                with png.open("rb") as image:
                    if image.read(8) != b"\x89PNG\r\n\x1a\n":
                        error = "Browser screenshot is not a PNG"
        if error and action == "archive":
            raise ValueError(f"Archive requires a board screenshot: {error}")
        folder = Path(tempfile.mkdtemp(prefix=f"{action}-{data['state']['ply']}-", dir=run))
        record = {"type": action, "timestamp": timestamp(), "label": label, "state": data["state"]}
        if error:
            record["screenshot_error"] = error
        else:
            target = folder / "board.png"
            png.rename(target)
            record["screenshot"] = str(target)
        if action == "archive":
            target = folder / "position.json"
            record["archive"] = str(target)
            with target.open("x", encoding="utf-8") as output:
                output.write(encode({**record, "fen": data["state"]["fen"], "models": meta["models"],
                                     "board_url": meta["board_url"], "watch_url": meta["watch_url"],
                                     "moves": data["moves"]}) + "\n")
        event(run, record)
        return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--space", type=int, required=True)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("state")
    sub.add_parser("publish")
    sub.add_parser("restore", help="replay verified moves into the live board without sending messages")
    move = sub.add_parser("move")
    move.add_argument("ply", type=int)
    move.add_argument("origin", metavar="FROM")
    move.add_argument("destination", metavar="TO")
    move.add_argument("--note-stdin", action="store_true")
    sub.add_parser("mark").add_argument("label", metavar="LABEL")
    sub.add_parser("archive").add_argument("label", metavar="LABEL", nargs="?")
    args = parser.parse_args()
    if not args.run.is_absolute() or not 0 < args.space < 2**53:
        raise ValueError("Expected an absolute --run and a positive integer --space")
    run = args.run.resolve()
    meta = json.loads((run / "run.json").read_text(encoding="utf-8"))
    url = meta["board_url"]
    parsed = urlsplit(url)
    if (parsed.scheme != "http" or parsed.hostname != "127.0.0.1" or not parsed.port
            or parsed.path != "/" or parsed.username is not None or parsed.fragment):
        raise ValueError("run.json must specify the exact local board URL")
    cfg = {"space": args.space, "url": url, "action": args.action}
    if args.action == "move":
        if (not 0 < args.ply < 2**53 or args.origin == args.destination or
                not all(re.fullmatch(r"[a-i][0-9]", s) for s in (args.origin, args.destination))):
            raise ValueError("Expected move PLY FROM TO with distinct squares a0 through i9")
        note = sys.stdin.readline(182).rstrip("\r\n")[:180] if args.note_stdin else ""
        cfg["move"] = {"ply": args.ply, "from": args.origin, "to": args.destination, "note": note}
    with (run / ".board.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if args.action == "move" and (run / "paused").exists():
            raise ValueError("Match paused by the user; no move made")
        moves, pending = read_journal(run)
        ledger = {"ply": len(moves)}
        setup = parse_qs(parsed.query, keep_blank_values=True).get("setup", [None])[0]
        cfg.update(ledger=ledger, replay=moves, opening=OPENINGS.get(setup, OPENINGS["standard"]))
        if args.action == "state":
            data = browser(cfg)
            state = data["state"]
            status = ledger_status(state, ledger, data["synced"])
            return {**state, "recorded_ply": ledger["ply"],
                    "ledger_status": "pending" if pending and status == "synced" else status,
                    **({"pending_ply": pending["step"]} if pending else {})}
        if pending and args.action != "restore":
            raise ValueError("Unresolved move intent; use state and restore, not another move")
        if args.action in ("mark", "archive"):
            return checkpoint(run, cfg, meta, args.label)
        public = (run / meta.get("public_dir", "public")).resolve()
        if run not in public.parents or not public.is_dir():
            raise ValueError("public_dir must be an existing directory inside the run")
        if args.action == "move":
            preview = browser(dict(cfg, action="preview"))["expected"]
            if (preview["step"], preview["from"], preview["to"]) != (args.ply, args.origin, args.destination):
                raise ValueError("Browser preview did not match the requested move")
            pending = {"type": "move", "timestamp": timestamp(), "move": f"{args.origin}->{args.destination}",
                       "note": note, **{key: preview[key] for key in
                                       ("step", "side", "fen", "result", "reason", "check", "capture")}}
            cfg["expected"] = dict(move_entry(pending, len(moves) + 1), check=pending["check"], capture=pending["capture"])
            if (run / "paused").exists():
                raise ValueError("Match paused by the user; no move made")
            event(run, {"type": "move-intent", "prefix": prefix_digest(moves), "expected": pending})
        elif pending:
            cfg.update(action="reconcile", expected=dict(move_entry(pending, len(moves) + 1), check=pending["check"]))
        data = browser(cfg)
        if args.action == "publish":
            return {"publishedPly": publish(public, data)}
        state = data["state"]
        if pending:
            commit_move(run, data, pending)
            if args.action == "restore":
                state.update(previous_ply=state["ply"], reconciled_ply=state["ply"])
        else:
            state["previous_ply"] = data["previousPly"]
        try:
            state["publishedPly"] = publish(public, data)
        except (OSError, ValueError) as err:
            state["publish_error"] = str(err)  # Re-publish the verified board, not the move.
        return state


if __name__ == "__main__":
    try:
        print(encode(main()))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(encode({"error": str(exc)}))
        sys.exit(1)
