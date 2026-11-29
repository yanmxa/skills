#!/usr/bin/env python3
"""Regression tests; real tmux runs only on a disposable, isolated socket."""
import argparse
import contextlib
import io
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import types
import unittest
from unittest.mock import patch
import uuid

SOURCE = Path(__file__).with_name("match.py")
match = types.ModuleType("chess_match_under_test")
match.__file__ = str(SOURCE)
# Compile explicitly, without import machinery or bytecode-cache writes.
exec(compile(SOURCE.read_text(encoding="utf-8"), str(SOURCE), "exec"), match.__dict__)


class PrepareTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()

    def prepare(self, name, **overrides):
        args = dict(red="test/red", black="test/black", referee=None,
                    red_auth="subscription", black_auth="subscription",
                    referee_auth=None, port=0, setup="standard", session=None, group=None)
        args.update(overrides)
        run = self.root / name
        with contextlib.redirect_stdout(io.StringIO()):
            match.prepare(argparse.Namespace(**args), run)
        return run, json.loads((run / "run.json").read_text())

    def test_short_unique_defaults(self):
        _, first = self.prepare("a")
        _, second = self.prepare("b")
        for cfg in (first, second):
            self.assertEqual(cfg["session"], "chess")
            self.assertRegex(cfg["group"], r"^xq-[0-9a-f]{8}$")
            self.assertEqual(cfg["window"], cfg["group"])
        self.assertNotEqual(first["group"], second["group"])

    def test_explicit_names_and_validation(self):
        _, cfg = self.prepare("explicit", session="custom-session", group="my_match")
        self.assertEqual((cfg["session"], cfg["group"], cfg["window"]),
                         ("custom-session", "my_match", "my_match"))
        for value in ("a", "xq-ab12cd34", "a" * 48):
            self.assertEqual(match.name(value), value)
        for value in ("", "a" * 49, "-bad", "a:b", "a.b", "a b"):
            with self.subTest(value=value), self.assertRaises(argparse.ArgumentTypeError):
                match.name(value)


@unittest.skipUnless(shutil.which("tmux"), "tmux is not installed")
class TmuxTests(PrepareTests):
    # Do not inherit preparation tests twice.
    test_short_unique_defaults = None
    test_explicit_names_and_validation = None

    def setUp(self):
        super().setUp()
        self.binary = shutil.which("tmux")
        self.socket = "chess-test-" + uuid.uuid4().hex
        # Both match.tmux_call and its direct subprocess.run resolve this wrapper.
        bindir = self.root / "bin"
        bindir.mkdir()
        wrapper = bindir / "tmux"
        wrapper.write_text("#!/bin/sh\nexec " + shlex.quote(self.binary) +
                           " -L " + shlex.quote(self.socket) + " -f /dev/null \"$@\"\n")
        wrapper.chmod(0o700)
        san = bindir / "san"
        san.write_text("#!/bin/sh\nexec sleep 300\n")
        san.chmod(0o700)
        env = patch.dict(os.environ, PATH=str(bindir) + os.pathsep + os.environ["PATH"])
        env.start()
        self.addCleanup(env.stop)
        # Registered last: stop only our server, before deleting its files.
        self.addCleanup(self.stop_server)
        self.run_dir, self.cfg = self.prepare("run")

    def call(self, *args):
        return subprocess.check_output(
            [self.binary, "-L", self.socket, "-f", "/dev/null", *args], text=True).strip()

    def stop_server(self):
        subprocess.run([self.binary, "-L", self.socket, "-f", "/dev/null", "kill-server"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)

    def start_match(self, run=None, cfg=None):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            match.tmux(run or self.run_dir, cfg or self.cfg)
        return json.loads(output.getvalue())

    def panes(self, target):
        return self.call("list-panes", "-t", target, "-F",
                         "#{pane_id}\t#{pane_pid}\t#{pane_current_path}")

    def test_existing_session_preserved_and_new_runs_get_windows(self):
        self.call("new-session", "-d", "-s", "chess", "-n", "sentinel",
                  "-x", "156", "-y", "42", "exec sleep 300")
        before = self.panes("=chess:=sentinel")
        first = self.start_match()
        other_run, other_cfg = self.prepare("other")
        second = self.start_match(other_run, other_cfg)
        self.assertFalse(first["reused"])
        self.assertFalse(second["reused"])
        self.assertEqual(self.panes("=chess:=sentinel"), before)
        self.assertEqual(set(self.call("list-windows", "-t", "=chess", "-F",
                                       "#{window_name}").splitlines()),
                         {"sentinel", self.cfg["window"], other_cfg["window"]})

    def test_same_run_idempotent_and_layout(self):
        first = self.start_match()
        target = "=chess:=" + self.cfg["window"]
        before = self.panes(target)
        self.assertEqual(len(before.splitlines()), 3)
        self.assertEqual([row.split("\t")[2] for row in before.splitlines()],
                         [str(self.run_dir / "sessions" / role) for role in match.ROLES])
        second = self.start_match()
        self.assertTrue(second["reused"])
        self.assertEqual(first["panes"], second["panes"])
        self.assertEqual(before, self.panes(target))  # Pane IDs AND process IDs unchanged.
        self.assertEqual(self.call("show-options", "-w", "-v", "-t", target,
                                   "window-size"), "latest")
        self.assertEqual(self.call("show-options", "-w", "-v", "-t", target,
                                   "main-pane-height"), "35%")
        geometry = [list(map(int, row.split())) for row in self.call(
            "list-panes", "-t", target, "-F",
            "#{pane_left} #{pane_top} #{pane_width} #{pane_height}").splitlines()]
        ref, red, black = geometry
        self.assertEqual(ref[:2], [0, 0])
        self.assertGreater(red[1], ref[1])
        self.assertEqual(red[1], black[1])
        self.assertEqual(red[3], black[3])
        self.assertLessEqual(abs(red[2] - black[2]), 1)
        self.assertGreater(black[0], red[0])

    def test_foreign_window_rejected_without_mutation(self):
        self.call("new-session", "-d", "-s", "chess", "-n", self.cfg["window"],
                  "-c", str(self.root), "exec sleep 300")
        target = "=chess:=" + self.cfg["window"]
        before = self.panes(target)
        options = self.call("show-options", "-w", "-t", target)
        with self.assertRaisesRegex(ValueError, "three role panes"):
            self.start_match()
        self.assertEqual(before, self.panes(target))
        self.assertEqual(options, self.call("show-options", "-w", "-t", target))
        # Three panes are insufficient: every role cwd must match exactly.
        ref = before.split("\t")[0]
        red = self.call("split-window", "-d", "-h", "-t", ref, "-P", "-F",
                        "#{pane_id}", "-c", str(self.root), "exec sleep 300")
        self.call("split-window", "-d", "-v", "-t", red,
                  "-c", str(self.root), "exec sleep 300")
        before = self.panes(target)
        with self.assertRaisesRegex(ValueError, "three role panes"):
            match.layout(self.run_dir, self.cfg)
        self.assertEqual(before, self.panes(target))
        self.assertEqual(options, self.call("show-options", "-w", "-t", target))


@unittest.skipUnless(shutil.which("node"), "Node.js is not installed")
class RulesTests(unittest.TestCase):
    def test_bundled_rules(self):
        subprocess.run(["node", "-e", """
const assert = require('node:assert/strict');
const {Xiangqi} = require(process.argv[1]);
const game = new Xiangqi();
assert.equal(game.moves().length, 44);

assert(game.load('4k4/9/9/9/9/9/9/4r4/4r4/5K3 b - - 0 1'));
assert(game.move({from: 'e2', to: 'f2'}));
assert(game.in_checkmate());

assert(game.load('4k4/9/4P4/3R1R3/9/9/9/9/9/3K5 b - - 0 1'));
assert(!game.in_check());
assert(game.in_stalemate());

// The bundled engine does not distinguish perpetual check from neutral repetition.
assert(game.load('4k4/5R3/9/9/9/9/9/9/9/3K5 r - - 0 1'));
for (const [i, move] of 'f8e8 e9f9 e8f8 f9e9 f8e8 e9f9 e8f8 f9e9'.split(' ').entries()) {
  assert(game.move({from: move.slice(0, 2), to: move.slice(2)}));
  if (i % 2 === 0) assert(game.in_check());
  if (i < 7) assert(!game.in_draw());
}
assert(game.in_threefold_repetition());
assert(game.in_draw());
""", str(match.BOARD / "xiangqi.js")], check=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
