#!/usr/bin/env python3
"""Multi-agent CLI runners for skill evaluation and description optimization.

Supports Antigravity (agy), San (san), Codex (codex), Claude Code (claude),
GitHub Copilot CLI (copilot), and Gemini CLI (gemini).
Each runner owns only three agent-specific boundaries:
  1. Project root discovery & temporary skill registration
  2. Non-interactive trigger-eval execution & stream event parsing
  3. Non-interactive single-turn text completion
"""

from __future__ import annotations

import json
import os
import select
import shutil
import subprocess
import tempfile
import time
import uuid
from abc import ABC, abstractmethod
from pathlib import Path

AGENT_NAMES: tuple[str, ...] = ("agy", "san", "codex", "claude", "copilot", "gemini")

_ENV_DETECTION: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("agy", ("ANTIGRAVITY_AGENT", "ANTIGRAVITY_CONVERSATION_ID", "ANTIGRAVITY_APP_DATA_DIR")),
    ("san", ("SAN_SESSION_ID", "SAN_DESK", "SAN_DESK_TERMINAL")),
    ("codex", ("CODEX_THREAD_ID", "CODEX_CI", "CODEX_SANDBOX")),
    ("claude", ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT")),
    ("copilot", ("COPILOT_CLI", "GITHUB_COPILOT_CLI")),
    ("gemini", ("GEMINI_CLI",)),
)


def detect_agent(preferred: str = "auto") -> str:
    """Resolve an agent name ('auto' or one of AGENT_NAMES) to an installed CLI."""
    if preferred != "auto":
        if preferred not in AGENT_NAMES:
            valid = ", ".join(("auto", *AGENT_NAMES))
            raise ValueError(f"Unsupported agent {preferred!r}. Choose from: {valid}")
        runner = get_runner(preferred)
        if shutil.which(runner.binary) is None:
            raise RuntimeError(f"Agent CLI {runner.binary!r} not found in PATH")
        return preferred

    for agent_name, env_keys in _ENV_DETECTION:
        if any(os.environ.get(k) for k in env_keys):
            runner = get_runner(agent_name)
            if shutil.which(runner.binary) is not None:
                return agent_name

    for agent_name in AGENT_NAMES:
        runner = get_runner(agent_name)
        if shutil.which(runner.binary) is not None:
            return agent_name

    binaries = ", ".join(get_runner(name).binary for name in AGENT_NAMES)
    raise RuntimeError(f"No supported coding agent CLI found in PATH (tried: {binaries})")


class AgentRunner(ABC):
    name: str
    binary: str
    root_markers: tuple[str, ...]
    skills_rel_dir: tuple[str, ...]

    def find_project_root(self, cwd: Path | None = None) -> Path:
        current = (cwd or Path.cwd()).resolve()
        for parent in (current, *current.parents):
            if any((parent / marker).exists() for marker in self.root_markers):
                return parent
        return current

    def register_temp_skill(
        self, project_root: Path, skill_name: str, description: str
    ) -> tuple[str, Path]:
        unique_id = uuid.uuid4().hex[:8]
        clean_name = f"{skill_name}-skill-{unique_id}"
        skill_dir = project_root.joinpath(*self.skills_rel_dir, clean_name)
        skill_dir.mkdir(parents=True, exist_ok=True)
        indented_desc = "\n  ".join(description.split("\n"))
        skill_content = (
            f"---\n"
            f"name: {clean_name}\n"
            f"description: |\n"
            f"  {indented_desc}\n"
            f"---\n\n"
            f"# {skill_name}\n\n"
            f"This skill handles: {description}\n"
        )
        (skill_dir / "SKILL.md").write_text(skill_content, encoding="utf-8")
        return clean_name, skill_dir

    def _base_env(self) -> dict[str, str]:
        return dict(os.environ)

    @abstractmethod
    def build_trigger_command(
        self, query: str, project_root: Path, timeout: int, model: str | None
    ) -> list[str]:
        ...

    @abstractmethod
    def parse_trigger_event(
        self, event: dict, clean_name: str, state: dict
    ) -> bool | None:
        """Return True (triggered), False (definitely not triggered), or None (keep reading)."""
        ...

    def run_trigger_query(
        self,
        query: str,
        skill_name: str,
        skill_description: str,
        timeout: int,
        project_root: Path,
        model: str | None = None,
    ) -> bool:
        clean_name, temp_path = self.register_temp_skill(
            project_root, skill_name, skill_description
        )
        try:
            cmd = self.build_trigger_command(query, project_root, timeout, model)
            process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                cwd=str(project_root),
                env=self._base_env(),
            )
            assert process.stdout is not None
            return self._stream_for_trigger(process, clean_name, timeout)
        finally:
            if temp_path.is_dir():
                shutil.rmtree(temp_path, ignore_errors=True)
            elif temp_path.exists():
                temp_path.unlink(missing_ok=True)

    def _stream_for_trigger(
        self, process: subprocess.Popen, clean_name: str, timeout: int
    ) -> bool:
        assert process.stdout is not None
        start_time = time.time()
        buffer = ""
        state: dict = {}

        try:
            while time.time() - start_time < timeout:
                if process.poll() is not None:
                    remaining = process.stdout.read()
                    if remaining:
                        buffer += remaining.decode("utf-8", errors="replace")
                    break

                ready, _, _ = select.select([process.stdout], [], [], 1.0)
                if not ready:
                    continue

                chunk = os.read(process.stdout.fileno(), 8192)
                if not chunk:
                    break
                buffer += chunk.decode("utf-8", errors="replace")

                decision, buffer = self._consume_buffer(buffer, clean_name, state)
                if decision is not None:
                    return decision

            if buffer.strip():
                decision, _ = self._consume_buffer(buffer + "\n", clean_name, state)
                if decision is not None:
                    return decision

            return bool(state.get("triggered", False))
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()

    def _consume_buffer(
        self, buffer: str, clean_name: str, state: dict
    ) -> tuple[bool | None, str]:
        while "\n" in buffer:
            line, buffer = buffer.split("\n", 1)
            line = line.strip()
            if not line:
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(event, dict):
                continue
            decision = self.parse_trigger_event(event, clean_name, state)
            if decision is not None:
                return decision, buffer
        return None, buffer

    @abstractmethod
    def complete_text(
        self,
        prompt: str,
        model: str | None = None,
        timeout: int = 300,
        cwd: Path | None = None,
    ) -> str:
        ...


class AgyRunner(AgentRunner):
    name = "agy"
    binary = "agy"
    root_markers = (".agents", ".agent", ".git")
    skills_rel_dir = (".agents", "skills")

    def build_trigger_command(
        self, query: str, project_root: Path, timeout: int, model: str | None
    ) -> list[str]:
        cmd = [
            self.binary,
            "--output-format",
            "stream-json",
            "--print-timeout",
            f"{timeout}s",
        ]
        if model:
            cmd.extend(["--model", model])
        cmd.append(f"-p={query}")
        return cmd

    def parse_trigger_event(
        self, event: dict, clean_name: str, state: dict
    ) -> bool | None:
        event_name = event.get("event")
        if event_name == "step_update":
            su = event.get("step_update", {})
            if su.get("step_type") == "tool":
                tool_info = su.get("tool_info", {})
                tool_name = (su.get("tool_name") or tool_info.get("name") or "").lower()
                params_blob = json.dumps(tool_info.get("parameters", {}), ensure_ascii=False)
                if tool_name in ("read_file", "read", "view_file", "skill"):
                    return clean_name in params_blob
                return False
        elif event_name == "result":
            return False
        return None

    def complete_text(
        self,
        prompt: str,
        model: str | None = None,
        timeout: int = 300,
        cwd: Path | None = None,
    ) -> str:
        cmd = [
            self.binary,
            "--output-format",
            "text",
            "--print-timeout",
            f"{timeout}s",
        ]
        if model:
            cmd.extend(["--model", model])
        cmd.append(f"-p={prompt}")
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            cwd=str(cwd) if cwd else None,
            env=self._base_env(),
            timeout=timeout,
        )
        if result.returncode != 0:
            raise RuntimeError(f"agy -p exited {result.returncode}\nstderr: {result.stderr}")
        return result.stdout


class SanRunner(AgentRunner):
    name = "san"
    binary = "san"
    root_markers = (".san", ".agents", ".git")
    skills_rel_dir = (".san", "skills")

    def build_trigger_command(
        self, query: str, project_root: Path, timeout: int, model: str | None
    ) -> list[str]:
        cmd = [
            self.binary,
            "-p",
            query,
            "--output",
            "json",
            "--no-desk",
            "--no-session",
        ]
        if model:
            cmd.extend(["--model", model])
        return cmd

    def parse_trigger_event(
        self, event: dict, clean_name: str, state: dict
    ) -> bool | None:
        ev_type = event.get("type")
        if ev_type == "tool_start":
            tool_name = (event.get("name") or "").lower()
            raw_input = event.get("input", "")
            input_blob = (
                raw_input
                if isinstance(raw_input, str)
                else json.dumps(raw_input, ensure_ascii=False)
            )
            if tool_name in ("skill", "read", "read_file"):
                return clean_name in input_blob
            return False
        elif ev_type == "result":
            return False
        return None

    def complete_text(
        self,
        prompt: str,
        model: str | None = None,
        timeout: int = 300,
        cwd: Path | None = None,
    ) -> str:
        cmd = [
            self.binary,
            "-p",
            "",
            "--output",
            "text",
            "--no-desk",
            "--no-session",
        ]
        if model:
            cmd.extend(["--model", model])
        result = subprocess.run(
            cmd,
            input=prompt,
            capture_output=True,
            text=True,
            cwd=str(cwd) if cwd else None,
            env=self._base_env(),
            timeout=timeout,
        )
        if result.returncode != 0:
            raise RuntimeError(f"san -p exited {result.returncode}\nstderr: {result.stderr}")
        return result.stdout


class CodexRunner(AgentRunner):
    name = "codex"
    binary = "codex"
    root_markers = (".agents", ".codex", ".git")
    skills_rel_dir = (".agents", "skills")

    def build_trigger_command(
        self, query: str, project_root: Path, timeout: int, model: str | None
    ) -> list[str]:
        cmd = [
            self.binary,
            "exec",
            "--json",
            "--ephemeral",
            "--skip-git-repo-check",
            "-C",
            str(project_root),
        ]
        if model:
            cmd.extend(["-m", model])
        cmd.append(query)
        return cmd

    def parse_trigger_event(
        self, event: dict, clean_name: str, state: dict
    ) -> bool | None:
        ev_type = event.get("type")
        if ev_type in ("item.started", "item.completed"):
            item = event.get("item", {})
            item_type = item.get("type", "")
            if item_type in ("tool_call", "command_execution", "file_read", "mcp_tool_call"):
                blob = json.dumps(item, ensure_ascii=False)
                if clean_name in blob:
                    return True
                if ev_type == "item.completed":
                    return False
        elif ev_type in ("turn.completed", "turn.failed"):
            return False
        return None

    def complete_text(
        self,
        prompt: str,
        model: str | None = None,
        timeout: int = 300,
        cwd: Path | None = None,
    ) -> str:
        work_dir = cwd or Path.cwd()
        with tempfile.NamedTemporaryFile(mode="r+", suffix=".txt", delete=False) as tmp:
            out_path = Path(tmp.name)
        try:
            cmd = [
                self.binary,
                "exec",
                "--ephemeral",
                "--skip-git-repo-check",
                "-C",
                str(work_dir),
                "-o",
                str(out_path),
            ]
            if model:
                cmd.extend(["-m", model])
            cmd.append("-")
            result = subprocess.run(
                cmd,
                input=prompt,
                capture_output=True,
                text=True,
                env=self._base_env(),
                timeout=timeout,
            )
            if result.returncode != 0:
                raise RuntimeError(
                    f"codex exec exited {result.returncode}\nstderr: {result.stderr}"
                )
            text = out_path.read_text(encoding="utf-8") if out_path.exists() else ""
            return text or result.stdout
        finally:
            out_path.unlink(missing_ok=True)


class ClaudeRunner(AgentRunner):
    name = "claude"
    binary = "claude"
    root_markers = (".claude", ".git")
    skills_rel_dir = (".claude", "skills")

    def _base_env(self) -> dict[str, str]:
        # Strip CLAUDECODE so nested `claude -p` calls are allowed inside a session.
        return {k: v for k, v in os.environ.items() if k != "CLAUDECODE"}

    def build_trigger_command(
        self, query: str, project_root: Path, timeout: int, model: str | None
    ) -> list[str]:
        cmd = [
            self.binary,
            "-p",
            query,
            "--output-format",
            "stream-json",
            "--verbose",
            "--include-partial-messages",
        ]
        if model:
            cmd.extend(["--model", model])
        return cmd

    def parse_trigger_event(
        self, event: dict, clean_name: str, state: dict
    ) -> bool | None:
        ev_type = event.get("type")
        if ev_type == "stream_event":
            se = event.get("event", {})
            se_type = se.get("type", "")
            if se_type == "content_block_start":
                cb = se.get("content_block", {})
                if cb.get("type") == "tool_use":
                    tool_name = cb.get("name", "")
                    if tool_name in ("Skill", "Read"):
                        state["pending_tool_name"] = tool_name
                        state["accumulated_json"] = ""
                    else:
                        return False
            elif se_type == "content_block_delta" and state.get("pending_tool_name"):
                delta = se.get("delta", {})
                if delta.get("type") == "input_json_delta":
                    state["accumulated_json"] = state.get("accumulated_json", "") + delta.get(
                        "partial_json", ""
                    )
                    if clean_name in state["accumulated_json"]:
                        return True
            elif se_type in ("content_block_stop", "message_stop"):
                if state.get("pending_tool_name"):
                    return clean_name in state.get("accumulated_json", "")
                if se_type == "message_stop":
                    return False
        elif ev_type == "assistant":
            message = event.get("message", {})
            for content_item in message.get("content", []):
                if content_item.get("type") != "tool_use":
                    continue
                tool_name = content_item.get("name", "")
                tool_input = content_item.get("input", {})
                if tool_name == "Skill" and clean_name in tool_input.get("skill", ""):
                    state["triggered"] = True
                elif tool_name == "Read" and clean_name in tool_input.get("file_path", ""):
                    state["triggered"] = True
                return bool(state.get("triggered", False))
        elif ev_type == "result":
            return bool(state.get("triggered", False))
        return None

    def complete_text(
        self,
        prompt: str,
        model: str | None = None,
        timeout: int = 300,
        cwd: Path | None = None,
    ) -> str:
        cmd = [self.binary, "-p", "--output-format", "text"]
        if model:
            cmd.extend(["--model", model])
        result = subprocess.run(
            cmd,
            input=prompt,
            capture_output=True,
            text=True,
            cwd=str(cwd) if cwd else None,
            env=self._base_env(),
            timeout=timeout,
        )
        if result.returncode != 0:
            raise RuntimeError(f"claude -p exited {result.returncode}\nstderr: {result.stderr}")
        return result.stdout


class CopilotRunner(AgentRunner):
    name = "copilot"
    binary = "copilot"
    root_markers = (".github", ".agents", ".git")
    skills_rel_dir = (".github", "skills")

    def build_trigger_command(
        self, query: str, project_root: Path, timeout: int, model: str | None
    ) -> list[str]:
        cmd = [
            self.binary,
            "-p",
            query,
            "--output-format",
            "json",
            "--allow-all-tools",
        ]
        if model:
            cmd.extend(["--model", model])
        return cmd

    def parse_trigger_event(
        self, event: dict, clean_name: str, state: dict
    ) -> bool | None:
        ev_type = event.get("type")
        data = event.get("data", {})
        if ev_type == "skill.invoked":
            blob = json.dumps(data, ensure_ascii=False)
            return clean_name in blob
        if ev_type == "tool.execution_start":
            tool_name = (data.get("toolName") or data.get("tool_name") or "").lower()
            args_blob = json.dumps(data.get("arguments", {}), ensure_ascii=False)
            if tool_name in ("skill", "read", "read_file", "fs_read", "view"):
                return clean_name in args_blob
            return False
        if ev_type in ("session.idle", "session.error", "result"):
            return False
        return None

    def complete_text(
        self,
        prompt: str,
        model: str | None = None,
        timeout: int = 300,
        cwd: Path | None = None,
    ) -> str:
        cmd = [self.binary, "-p", prompt, "--output-format", "json"]
        if model:
            cmd.extend(["--model", model])
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            cwd=str(cwd) if cwd else None,
            env=self._base_env(),
            timeout=timeout,
        )
        if result.returncode != 0:
            raise RuntimeError(f"copilot -p exited {result.returncode}\nstderr: {result.stderr}")
        chunks: list[str] = []
        for line in result.stdout.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if event.get("type") == "assistant.message":
                content = event.get("data", {}).get("content", "")
                if content:
                    chunks.append(content)
        return "".join(chunks) if chunks else result.stdout


class GeminiRunner(AgentRunner):
    name = "gemini"
    binary = "gemini"
    root_markers = (".gemini", ".agents", ".git")
    skills_rel_dir = (".gemini", "skills")

    def build_trigger_command(
        self, query: str, project_root: Path, timeout: int, model: str | None
    ) -> list[str]:
        cmd = [self.binary, "-p", query, "--output-format", "stream-json"]
        if model:
            cmd.extend(["-m", model])
        return cmd

    def parse_trigger_event(
        self, event: dict, clean_name: str, state: dict
    ) -> bool | None:
        ev_type = event.get("type")
        if ev_type == "tool_use":
            tool_name = (event.get("tool_name") or "").lower()
            params_blob = json.dumps(event.get("parameters", {}), ensure_ascii=False)
            if tool_name in ("activate_skill", "skill", "read_file", "read"):
                return clean_name in params_blob
            return False
        if ev_type == "result":
            return False
        return None

    def complete_text(
        self,
        prompt: str,
        model: str | None = None,
        timeout: int = 300,
        cwd: Path | None = None,
    ) -> str:
        cmd = [self.binary, "--output-format", "text"]
        if model:
            cmd.extend(["-m", model])
        result = subprocess.run(
            cmd,
            input=prompt,
            capture_output=True,
            text=True,
            cwd=str(cwd) if cwd else None,
            env=self._base_env(),
            timeout=timeout,
        )
        if result.returncode != 0:
            raise RuntimeError(f"gemini exited {result.returncode}\nstderr: {result.stderr}")
        return result.stdout


_RUNNERS: dict[str, AgentRunner] = {
    "agy": AgyRunner(),
    "san": SanRunner(),
    "codex": CodexRunner(),
    "claude": ClaudeRunner(),
    "copilot": CopilotRunner(),
    "gemini": GeminiRunner(),
}


def get_runner(agent: str = "auto") -> AgentRunner:
    resolved = detect_agent(agent) if agent == "auto" else agent
    if resolved not in _RUNNERS:
        valid = ", ".join(("auto", *AGENT_NAMES))
        raise ValueError(f"Unsupported agent {agent!r}. Choose from: {valid}")
    return _RUNNERS[resolved]


def complete_text(
    prompt: str,
    model: str | None = None,
    agent: str = "auto",
    timeout: int = 300,
    cwd: Path | None = None,
) -> str:
    resolved = detect_agent(agent)
    return get_runner(resolved).complete_text(prompt, model=model, timeout=timeout, cwd=cwd)
