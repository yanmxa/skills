"""Isolated tests for the board bridge journal and command orchestration."""
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import board


class BoardTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.run = Path(temporary.name).resolve()
        (self.run / "public").mkdir()
        (self.run / "run.json").write_text(json.dumps({"board_url": "http://127.0.0.1:8282/?setup=endgame"}))
        self.preview = dict(step=1, side="red", fen="after", result="in-progress", reason="",
                            check=False, capture=None, **{"from": "a7", "to": "b7"})
        self.after = dict(ply=1, fen="after", result="in-progress", reason="", check=False,
                          last_move="a7->b7")
        self.response = dict(state=self.after, snapshot={"ply": 1, "html": "fixture"})
        self.browser = Mock()

    def cli(self, *args):
        argv = ["board.py", "--run", str(self.run), "--space", "1", *args]
        with patch.object(sys, "argv", argv), patch.object(board, "browser", self.browser):
            return board.main()

    def move(self):
        with patch.object(sys, "stdin", io.StringIO("public note\n")):
            return self.cli("move", "1", "a7", "b7", "--note-stdin")

    def interrupted_move(self):
        def browser(cfg):
            if cfg["action"] == "preview":
                self.assertEqual(cfg["opening"], board.OPENINGS["endgame"])
                self.assertEqual(board.read_journal(self.run), ([], None))
                return {"expected": self.preview}
            self.assertEqual(cfg["action"], "move")
            moves, intent = board.read_journal(self.run)
            self.assertEqual(moves, [])
            self.assertEqual(intent["note"], "public note")
            raise ValueError("Browser timed out")

        self.browser.side_effect = browser
        with self.assertRaisesRegex(ValueError, "timed out"):
            self.move()
        self.browser.reset_mock(side_effect=True)

    def test_interrupted_move_can_only_be_reconciled_explicitly(self):
        self.interrupted_move()
        self.browser.return_value = {"state": self.after, "synced": False}
        state = self.cli("state")
        self.assertEqual((state["ledger_status"], state["pending_ply"]), ("ahead", 1))
        self.browser.reset_mock()
        with self.assertRaisesRegex(ValueError, "Unresolved move intent"):
            self.move()
        self.browser.assert_not_called()

        (self.run / "paused").touch()
        self.browser.return_value = self.response
        self.assertEqual(self.cli("restore")["reconciled_ply"], 1)
        cfg = self.browser.call_args.args[0]
        self.assertEqual(cfg["action"], "reconcile")
        self.assertNotIn("move", cfg)
        self.assertEqual(cfg["expected"]["fen"], "after")
        self.assertTrue((self.run / "paused").exists())
        moves, pending = board.read_journal(self.run)
        self.assertEqual([m["note"] for m in moves], ["public note"])
        self.assertIsNone(pending)
        self.browser.return_value = dict(self.response, previousPly=1)
        self.cli("restore")
        self.assertEqual(self.browser.call_args.args[0]["action"], "restore")
        self.assertEqual(board.read_journal(self.run), (moves, None))

    def test_failed_verification_keeps_pending_and_never_clicks(self):
        self.interrupted_move()
        journal = self.run / "events.jsonl"
        original = journal.read_bytes()
        self.browser.side_effect = ValueError("Pending move cannot be verified on this board")
        with self.assertRaisesRegex(ValueError, "cannot be verified"):
            self.cli("restore")
        self.assertEqual(self.browser.call_args.args[0]["action"], "reconcile")
        self.browser.side_effect = None
        self.browser.return_value = {"state": dict(self.after, fen="divergent")}
        with self.assertRaisesRegex(ValueError, "did not match"):
            self.cli("restore")
        self.assertEqual(journal.read_bytes(), original)

    def test_successful_move_has_one_accepted_event(self):
        self.browser.side_effect = [{"expected": self.preview}, self.response]
        self.assertEqual(self.move()["publishedPly"], 1)
        self.assertEqual([call.args[0]["action"] for call in self.browser.call_args_list], ["preview", "move"])
        rows = [json.loads(line) for line in (self.run / "events.jsonl").read_text().splitlines()]
        self.assertEqual([row["type"] for row in rows], ["move-intent", "move"])
        self.assertEqual(rows[0]["expected"], rows[1])

    def test_invalid_prefix_fails_closed(self):
        self.interrupted_move()
        journal = self.run / "events.jsonl"
        row = json.loads(journal.read_text())
        row["prefix"] = "invalid"
        journal.write_text(board.encode(row) + "\n")
        with self.assertRaisesRegex(ValueError, "Invalid or overlapping move intent"):
            self.cli("restore")
        self.browser.assert_not_called()

    def test_intent_write_failure_never_clicks(self):
        self.browser.return_value = {"expected": self.preview}
        with patch.object(board.os, "fsync", side_effect=OSError("fsync failed")):
            with self.assertRaisesRegex(OSError, "fsync failed"):
                self.move()
        self.assertEqual([call.args[0]["action"] for call in self.browser.call_args_list], ["preview"])

    def test_legacy_move_without_intent_remains_readable(self):
        board.event(self.run, {"type": "move", "step": 1, "side": "red", "move": "a7->b7",
                               "fen": "after", "result": "in-progress", "reason": "", "note": "legacy"})
        moves, pending = board.read_journal(self.run)
        self.assertIsNone(pending)
        self.assertEqual(moves[0]["note"], "legacy")
        self.browser.return_value = dict(self.response, previousPly=0)
        self.cli("restore")
        self.assertEqual(self.browser.call_args.args[0]["replay"], moves)

    def test_zero_ply_divergence_surfaces_in_state(self):
        self.browser.return_value = {"state": dict(self.after, ply=0, fen="wrong"), "synced": False}
        self.assertEqual(self.cli("state")["ledger_status"], "diverged")
        self.assertEqual(self.browser.call_args.args[0]["opening"], board.OPENINGS["endgame"])


    @unittest.skipUnless(shutil.which("node"), "Node.js is not installed")
    def test_bridge_verifies_history_after_move_and_restore(self):
        engine = Path(board.__file__).resolve().parents[1] / "assets/board/xiangqi.js"
        fixture = r'''
const assert = require('node:assert/strict');
const {Xiangqi} = require(process.argv[1]);
const opening = process.argv[2];
const game = new Xiangqi();
assert(game.load(opening));
let rows = [], last = null;
function apply(move) {
  last = game.move(move);
  assert(last);
  rows.push({firstElementChild: {textContent: rows.length + 1}, querySelector: key =>
    key === 'strong' ? {textContent: `${last.from}→${last.to}`} : null});
}
const window = {
  xiangqiLegalMoves: () => game.moves().map(move => `${move.slice(0, 2)}-${move.slice(2)}`),
  xiangqiRestore: entries => entries.forEach(apply), dispatchEvent() {},
};
const location = {href: 'fixture'};
class CustomEvent {}
const document = {
  getElementById(id) {
    return {
      status: {dataset: {turn: game.turn() === 'r' ? 'red' : 'black', result: 'in-progress', reason: ''}},
      ply: {textContent: rows.length}, position: {textContent: game.fen()},
      'last-move': {dataset: last || {}}, 'moves-red': {children: rows}, 'moves-black': {children: []},
    }[id];
  },
  querySelector(selector) {
    if (selector.includes('a3')) return {dataset: {color: 'red'}, getAttribute: () => 'false', click() {}};
    if (selector.includes('a4')) return {dataset: {}, click: () => apply({from: 'a3', to: 'a4'})};
    return null;
  },
};
const page = {evaluate: (callback, data) => callback(data)};
const task = {tabs: async () => [{url: 'fixture', label: 'p1'}], page: () => page};
const listTaskSpaces = async () => [{id: 1, ownership: 'agent'}];
const taskSpace = async () => task;
const cfg = {space: 1, url: 'fixture', ledger: {ply: 0}, replay: [], opening,
  action: 'preview', move: {ply: 1, from: 'a3', to: 'a4', note: ''}};
async function verify() {
  cfg.expected = (await run()).expected;
  cfg.action = 'move';
  assert.equal((await run()).state.ply, 1);
  cfg.action = 'reconcile';
  assert.equal((await run()).state.ply, 1);
  assert(game.load(opening));
  rows = []; last = null;
  cfg.replay = [cfg.expected];
  cfg.action = 'restore';
  assert.equal((await run()).state.ply, 1);
}
verify().catch(error => { console.error(error); process.exitCode = 1; });
'''
        bridge = board.SCRIPT.split('\ntry {\n  console.log', 1)[0]
        subprocess.run(["node", "-e", bridge + fixture, str(engine), board.OPENINGS["standard"]], check=True)


if __name__ == "__main__":
    unittest.main()
