#!/usr/bin/env python3
"""Unit tests for multi-agent skill-creator scripts."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.aggregate_benchmark import generate_benchmark
from scripts.runners import (
    AgyRunner,
    ClaudeRunner,
    CodexRunner,
    CopilotRunner,
    GeminiRunner,
    SanRunner,
    detect_agent,
)
from scripts.sync_upstream import compare_trees, load_manifest
from scripts.utils import parse_skill_md

SKILL_DIR = Path(__file__).resolve().parent.parent


class RunnerDetectionTests(unittest.TestCase):
    def test_detect_agent_prefers_active_host_env(self) -> None:
        env = {"SAN_SESSION_ID": "abc"}
        with mock.patch.dict(os.environ, env, clear=True):
            with mock.patch("scripts.runners.shutil.which", return_value="/usr/local/bin/mock"):
                self.assertEqual(detect_agent("auto"), "san")

    def test_detect_agent_prefers_antigravity_env(self) -> None:
        env = {"ANTIGRAVITY_AGENT": "1"}
        with mock.patch.dict(os.environ, env, clear=True):
            with mock.patch("scripts.runners.shutil.which", return_value="/usr/local/bin/mock"):
                self.assertEqual(detect_agent("auto"), "agy")

    def test_detect_agent_falls_back_to_installed_cli(self) -> None:
        def fake_which(binary: str) -> str | None:
            return "/bin/codex" if binary == "codex" else None

        with mock.patch.dict(os.environ, {}, clear=True):
            with mock.patch("scripts.runners.shutil.which", side_effect=fake_which):
                self.assertEqual(detect_agent("auto"), "codex")

    def test_detect_agent_rejects_unknown_name(self) -> None:
        with self.assertRaises(ValueError):
            detect_agent("unknown-agent")


class TriggerEventParsingTests(unittest.TestCase):
    def test_agy_trigger_detection(self) -> None:
        runner = AgyRunner()
        hit = {
            "event": "step_update",
            "step_update": {
                "step_type": "tool",
                "tool_name": "read_file",
                "tool_info": {
                    "name": "read_file",
                    "parameters": {"Path": "/repo/.agents/skills/demo-skill-1234abcd/SKILL.md"},
                },
            },
        }
        miss_other_tool = {
            "event": "step_update",
            "step_update": {
                "step_type": "tool",
                "tool_name": "run_command",
                "tool_info": {"name": "run_command", "parameters": {"CommandLine": "ls"}},
            },
        }
        self.assertIs(runner.parse_trigger_event(hit, "demo-skill-1234abcd", {}), True)
        self.assertIs(runner.parse_trigger_event(miss_other_tool, "demo-skill-1234abcd", {}), False)
        self.assertIs(runner.parse_trigger_event({"event": "result"}, "demo-skill-1234abcd", {}), False)

    def test_san_trigger_detection(self) -> None:
        runner = SanRunner()
        hit_skill = {"type": "tool_start", "name": "Skill", "input": '{"skill":"demo-skill-1234abcd"}'}
        hit_read = {"type": "tool_start", "name": "Read", "input": '{"file_path":".san/skills/demo-skill-1234abcd/SKILL.md"}'}
        miss_bash = {"type": "tool_start", "name": "Bash", "input": '{"command":"ls"}'}
        self.assertIs(runner.parse_trigger_event(hit_skill, "demo-skill-1234abcd", {}), True)
        self.assertIs(runner.parse_trigger_event(hit_read, "demo-skill-1234abcd", {}), True)
        self.assertIs(runner.parse_trigger_event(miss_bash, "demo-skill-1234abcd", {}), False)
        self.assertIs(runner.parse_trigger_event({"type": "result"}, "demo-skill-1234abcd", {}), False)

    def test_codex_trigger_detection(self) -> None:
        runner = CodexRunner()
        hit = {
            "type": "item.completed",
            "item": {
                "type": "command_execution",
                "command": "cat .agents/skills/demo-skill-1234abcd/SKILL.md",
            },
        }
        miss = {
            "type": "item.completed",
            "item": {"type": "command_execution", "command": "ls -la"},
        }
        self.assertIs(runner.parse_trigger_event(hit, "demo-skill-1234abcd", {}), True)
        self.assertIs(runner.parse_trigger_event(miss, "demo-skill-1234abcd", {}), False)
        self.assertIs(runner.parse_trigger_event({"type": "turn.completed"}, "demo-skill-1234abcd", {}), False)

    def test_claude_trigger_detection(self) -> None:
        runner = ClaudeRunner()
        state: dict = {}
        start = {
            "type": "stream_event",
            "event": {
                "type": "content_block_start",
                "content_block": {"type": "tool_use", "name": "Skill"},
            },
        }
        delta = {
            "type": "stream_event",
            "event": {
                "type": "content_block_delta",
                "delta": {"type": "input_json_delta", "partial_json": '{"skill":"demo-skill-1234abcd"}'},
            },
        }
        self.assertIsNone(runner.parse_trigger_event(start, "demo-skill-1234abcd", state))
        self.assertIs(runner.parse_trigger_event(delta, "demo-skill-1234abcd", state), True)

    def test_copilot_trigger_detection(self) -> None:
        runner = CopilotRunner()
        hit_skill = {"type": "skill.invoked", "data": {"skill": "demo-skill-1234abcd"}}
        hit_read = {
            "type": "tool.execution_start",
            "data": {"toolName": "fs_read", "arguments": {"path": ".github/skills/demo-skill-1234abcd/SKILL.md"}},
        }
        miss_bash = {
            "type": "tool.execution_start",
            "data": {"toolName": "bash", "arguments": {"command": "ls"}},
        }
        self.assertIs(runner.parse_trigger_event(hit_skill, "demo-skill-1234abcd", {}), True)
        self.assertIs(runner.parse_trigger_event(hit_read, "demo-skill-1234abcd", {}), True)
        self.assertIs(runner.parse_trigger_event(miss_bash, "demo-skill-1234abcd", {}), False)
        self.assertIs(runner.parse_trigger_event({"type": "session.idle"}, "demo-skill-1234abcd", {}), False)

    def test_gemini_trigger_detection(self) -> None:
        runner = GeminiRunner()
        hit_activate = {
            "type": "tool_use",
            "tool_name": "activate_skill",
            "parameters": {"name": "demo-skill-1234abcd"},
        }
        miss_tool = {
            "type": "tool_use",
            "tool_name": "run_shell_command",
            "parameters": {"command": "ls"},
        }
        self.assertIs(runner.parse_trigger_event(hit_activate, "demo-skill-1234abcd", {}), True)
        self.assertIs(runner.parse_trigger_event(miss_tool, "demo-skill-1234abcd", {}), False)
        self.assertIs(runner.parse_trigger_event({"type": "result"}, "demo-skill-1234abcd", {}), False)

    def test_register_temp_skill_paths(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for runner, expected_root in (
                (AgyRunner(), ".agents"),
                (SanRunner(), ".san"),
                (CodexRunner(), ".agents"),
                (ClaudeRunner(), ".claude"),
                (CopilotRunner(), ".github"),
                (GeminiRunner(), ".gemini"),
            ):
                clean_name, skill_dir = runner.register_temp_skill(root, "demo", "line1\nline2")
                self.assertEqual(skill_dir, root / expected_root / "skills" / clean_name)
                name, desc, _ = parse_skill_md(skill_dir)
                self.assertEqual(name, clean_name)
                self.assertEqual(desc, "line1 line2")

    def test_agy_command_attaches_prompt_to_p_flag(self) -> None:
        runner = AgyRunner()
        cmd = runner.build_trigger_command("--leading-dash query", Path("/tmp"), 30, "test-model")
        self.assertIn("-p=--leading-dash query", cmd)
        self.assertIn("--output-format", cmd)
        self.assertIn("--model", cmd)


class AggregateBenchmarkTests(unittest.TestCase):
    def test_supports_direct_and_run_subdirectory_layouts(self) -> None:
        grading_payload = {
            "expectations": [{"text": "ok", "passed": True, "evidence": "found"}],
            "summary": {"passed": 1, "failed": 0, "total": 1, "pass_rate": 1.0},
            "timing": {"total_duration_seconds": 5.0},
        }
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            direct_dir = base / "eval-0" / "with_skill"
            direct_dir.mkdir(parents=True)
            (direct_dir / "grading.json").write_text(json.dumps(grading_payload))

            nested_dir = base / "eval-0" / "without_skill" / "run-1"
            nested_dir.mkdir(parents=True)
            (nested_dir / "grading.json").write_text(
                json.dumps({**grading_payload, "summary": {"passed": 0, "failed": 1, "total": 1, "pass_rate": 0.0}})
            )

            bench = generate_benchmark(base, skill_name="demo")
            self.assertEqual(bench["run_summary"]["with_skill"]["pass_rate"]["mean"], 1.0)
            self.assertEqual(bench["run_summary"]["without_skill"]["pass_rate"]["mean"], 0.0)


class UpstreamSyncTests(unittest.TestCase):
    def test_compare_trees_reports_updates_and_untracked(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            local_dir = root / "local"
            upstream_dir = root / "upstream"
            (local_dir / "references").mkdir(parents=True)
            (upstream_dir / "agents").mkdir(parents=True)

            (local_dir / "references" / "grader.md").write_text("v1")
            (upstream_dir / "agents" / "grader.md").write_text("v2")
            (upstream_dir / "agents" / "brand_new.md").write_text("new")

            manifest = {
                "files": [
                    {"local": "references/grader.md", "upstream": "agents/grader.md", "mode": "verbatim"}
                ]
            }
            report = compare_trees(local_dir, upstream_dir, manifest, {"agents/grader.md"})
            self.assertEqual(len(report["verbatim_updates"]), 1)
            self.assertEqual(report["untracked_upstream"], ["agents/brand_new.md"])

    def test_manifest_paths_exist(self) -> None:
        manifest = load_manifest()
        for entry in manifest["files"]:
            self.assertTrue((SKILL_DIR / entry["local"]).exists(), f"Missing {entry['local']}")


if __name__ == "__main__":
    unittest.main()
