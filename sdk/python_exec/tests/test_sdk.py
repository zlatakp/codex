from __future__ import annotations

import json
import os
import stat
from pathlib import Path

import pytest

from codex_sdk import Codex, CodexOptions, ThreadOptions, TurnOptions
from codex_sdk import exec as exec_module


FAKE_CODEX = """#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def main() -> int:
    log_path = Path(os.environ["CODEX_SDK_TEST_LOG"])
    entry = {
        "argv": sys.argv[1:],
        "stdin": sys.stdin.read(),
        "originator": os.environ.get("CODEX_INTERNAL_ORIGINATOR_OVERRIDE"),
        "api_key": os.environ.get("CODEX_API_KEY"),
    }

    if "--output-schema" in entry["argv"]:
        index = entry["argv"].index("--output-schema")
        schema_path = Path(entry["argv"][index + 1])
        entry["output_schema_path"] = str(schema_path)
        entry["output_schema"] = json.loads(schema_path.read_text(encoding="utf-8"))

    with log_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry) + "\\n")

    if os.environ.get("CODEX_SDK_TEST_FAIL_EXEC") == "1":
        print("boom", file=sys.stderr)
        return 2

    events = json.loads(os.environ.get("CODEX_SDK_TEST_EVENTS", "[]"))
    if not events:
        events = [
            {"type": "thread.started", "thread_id": "thread_123"},
            {"type": "turn.started"},
            {
                "type": "item.completed",
                "item": {"id": "item_1", "type": "agent_message", "text": "Hi!"},
            },
            {
                "type": "turn.completed",
                "usage": {
                    "input_tokens": 42,
                    "cached_input_tokens": 12,
                    "output_tokens": 5,
                },
            },
        ]

    for event in events:
        print(json.dumps(event), flush=True)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
"""


@pytest.fixture
def fake_codex(tmp_path: Path) -> tuple[Path, Path]:
    script = tmp_path / "fake_codex.py"
    script.write_text(FAKE_CODEX, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    log = tmp_path / "invocations.jsonl"
    return script, log


def test_run_collects_items_and_usage(fake_codex: tuple[Path, Path]) -> None:
    script, log = fake_codex
    codex = Codex(
        CodexOptions(
            codex_path_override=str(script),
            env=build_env(CODEX_SDK_TEST_LOG=str(log)),
        )
    )

    thread = codex.start_thread()
    result = thread.run("Hello, world!")

    assert result.final_response == "Hi!"
    assert result.items == [{"id": "item_1", "type": "agent_message", "text": "Hi!"}]
    assert result.usage == {
        "input_tokens": 42,
        "cached_input_tokens": 12,
        "output_tokens": 5,
    }
    assert thread.id == "thread_123"

    invocation = read_invocations(log)[0]
    assert invocation["argv"][:2] == ["exec", "--experimental-json"]
    assert invocation["stdin"] == "Hello, world!"
    assert invocation["originator"] == "codex_sdk_py"


def test_run_forwards_options_images_and_schema(fake_codex: tuple[Path, Path]) -> None:
    script, log = fake_codex
    codex = Codex(
        CodexOptions(
            codex_path_override=str(script),
            base_url="https://example.test",
            api_key="secret",
            config={
                "approval_policy": "never",
                "sandbox_workspace_write": {"network_access": True},
                "tool_rules": {"allow": ["git status", "git diff"]},
            },
            env=build_env(CODEX_SDK_TEST_LOG=str(log)),
        )
    )
    thread = codex.start_thread(
        ThreadOptions(
            model="gpt-test-1",
            sandbox_mode="workspace-write",
            working_directory="/tmp/project",
            skip_git_repo_check=True,
            model_reasoning_effort="high",
            network_access_enabled=True,
            web_search_mode="cached",
            approval_policy="on-request",
            additional_directories=["../backend", "/tmp/shared"],
        )
    )
    schema = {
        "type": "object",
        "properties": {"answer": {"type": "string"}},
        "required": ["answer"],
        "additionalProperties": False,
    }

    thread.run(
        [
            {"type": "text", "text": "Describe file changes"},
            {"type": "text", "text": "Focus on impacted tests"},
            {"type": "local_image", "path": "/tmp/one.png"},
            {"type": "local_image", "path": "/tmp/two.jpg"},
        ],
        turn_options=TurnOptions(output_schema=schema),
    )

    invocation = read_invocations(log)[0]
    argv = invocation["argv"]
    assert_pair(argv, "--model", "gpt-test-1")
    assert_pair(argv, "--sandbox", "workspace-write")
    assert_pair(argv, "--cd", "/tmp/project")
    assert_pair(argv, "--config", 'approval_policy="never"')
    assert_pair(argv, "--config", "sandbox_workspace_write.network_access=true")
    assert_pair(argv, "--config", 'tool_rules.allow=["git status", "git diff"]')
    assert_pair(argv, "--config", 'openai_base_url="https://example.test"')
    assert_pair(argv, "--config", 'model_reasoning_effort="high"')
    assert_pair(argv, "--config", 'web_search="cached"')
    assert_pair(argv, "--config", 'approval_policy="on-request"')
    assert "--skip-git-repo-check" in argv
    assert argv.count("--add-dir") == 2
    assert argv.count("--image") == 2
    assert invocation["stdin"] == "Describe file changes\n\nFocus on impacted tests"
    assert invocation["api_key"] == "secret"
    assert invocation["output_schema"] == schema
    assert not Path(invocation["output_schema_path"]).exists()


def test_resume_thread_uses_resume_args(fake_codex: tuple[Path, Path]) -> None:
    script, log = fake_codex
    env = build_env(CODEX_SDK_TEST_LOG=str(log))
    codex = Codex(CodexOptions(codex_path_override=str(script), env=env))

    original = codex.start_thread()
    original.run("first input")
    resumed = codex.resume_thread(original.id or "missing-thread")
    resumed.run(
        [
            {"type": "text", "text": "second input"},
            {"type": "local_image", "path": "/tmp/example.png"},
        ]
    )

    invocations = read_invocations(log)
    second_argv = invocations[1]["argv"]
    resume_index = second_argv.index("resume")
    image_index = second_argv.index("--image")
    assert second_argv[resume_index + 1] == "thread_123"
    assert resume_index < image_index


def test_run_raises_on_turn_failed(fake_codex: tuple[Path, Path]) -> None:
    script, log = fake_codex
    env = {
        **build_env(CODEX_SDK_TEST_LOG=str(log)),
        "CODEX_SDK_TEST_EVENTS": json.dumps(
            [
                {"type": "thread.started", "thread_id": "thread_123"},
                {"type": "turn.started"},
                {"type": "turn.failed", "error": {"message": "Nope"}},
            ]
        ),
    }
    codex = Codex(CodexOptions(codex_path_override=str(script), env=env))

    with pytest.raises(RuntimeError, match="Nope"):
        codex.start_thread().run("fail")


def test_run_rejects_conflicting_turn_options(fake_codex: tuple[Path, Path]) -> None:
    script, log = fake_codex
    codex = Codex(
        CodexOptions(
            codex_path_override=str(script),
            env=build_env(CODEX_SDK_TEST_LOG=str(log)),
        )
    )

    with pytest.raises(ValueError, match="either turn_options or output_schema"):
        codex.start_thread().run(
            "conflict",
            turn_options=TurnOptions(output_schema={"type": "object"}),
            output_schema={"type": "object"},
        )


def test_find_codex_path_prefers_code_bin_env(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    env_binary = tmp_path / "env-codex"
    env_binary.write_text("", encoding="utf-8")

    monkeypatch.setattr(exec_module, "_repo_local_codex_path", lambda: Path("/tmp/repo-codex"))
    monkeypatch.setattr(exec_module.shutil, "which", lambda _name, path=None: "/usr/local/bin/codex")

    assert exec_module.find_codex_path({"CODEX_BIN": str(env_binary)}) == str(env_binary)


def test_find_codex_path_uses_repo_local_build_before_path(monkeypatch: pytest.MonkeyPatch) -> None:
    repo_binary = Path("/tmp/repo-local-codex")

    monkeypatch.setattr(exec_module, "_repo_local_codex_path", lambda: repo_binary)
    monkeypatch.setattr(exec_module.shutil, "which", lambda _name, path=None: "/usr/local/bin/codex")

    assert exec_module.find_codex_path() == str(repo_binary)


def test_find_codex_path_uses_path_when_other_sources_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(exec_module, "_repo_local_codex_path", lambda: None)
    monkeypatch.setattr(exec_module.shutil, "which", lambda _name, path=None: "/usr/local/bin/codex")

    assert exec_module.find_codex_path() == "/usr/local/bin/codex"


def test_find_codex_path_raises_clear_error_when_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(exec_module, "_repo_local_codex_path", lambda: None)
    monkeypatch.setattr(exec_module.shutil, "which", lambda _name, path=None: None)

    with pytest.raises(FileNotFoundError, match="Unable to locate the codex binary"):
        exec_module.find_codex_path({})


def read_invocations(log: Path) -> list[dict[str, object]]:
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]


def assert_pair(argv: list[str], flag: str, value: str) -> None:
    for index, token in enumerate(argv):
        if token == flag and argv[index + 1] == value:
            return
    raise AssertionError(f"Missing pair {flag} {value} in {argv}")


def build_env(**extra: str) -> dict[str, str]:
    env = {"PATH": os.environ.get("PATH", "")}
    env.update(extra)
    return env
