from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, Mapping

from .options import (
    ApprovalMode,
    CodexConfigObject,
    CodexConfigValue,
    ModelReasoningEffort,
    SandboxMode,
    WebSearchMode,
)

INTERNAL_ORIGINATOR_ENV = "CODEX_INTERNAL_ORIGINATOR_OVERRIDE"
PYTHON_SDK_ORIGINATOR = "codex_sdk_py"


def _repo_local_codex_path() -> Path | None:
    binary_name = "codex.exe" if os.name == "nt" else "codex"
    repo_root = Path(__file__).resolve().parents[4]
    candidate = repo_root / "codex-rs" / "target" / "debug" / binary_name
    if candidate.is_file():
        return candidate
    return None


def _env_codex_path(env: Mapping[str, str]) -> Path | None:
    raw = env.get("CODEX_BIN")
    if raw is None:
        return None

    candidate = Path(raw).expanduser()
    if candidate.is_file():
        return candidate

    raise FileNotFoundError(
        f"CODEX_BIN points to a missing codex binary: {candidate}"
    )


def find_codex_path(env: Mapping[str, str] | None = None) -> str:
    resolved_env = os.environ if env is None else env

    env_path = _env_codex_path(resolved_env)
    if env_path is not None:
        return str(env_path)

    repo_local = _repo_local_codex_path()
    if repo_local is not None:
        return str(repo_local)

    path = shutil.which("codex", path=resolved_env.get("PATH"))
    if path is not None:
        return path

    raise FileNotFoundError(
        "Unable to locate the codex binary. Set codex_path_override, set CODEX_BIN, "
        "build codex-rs/target/debug/codex in this repo, or ensure `codex` is on PATH."
    )


@dataclass(slots=True)
class CodexExecArgs:
    input: str
    base_url: str | None = None
    api_key: str | None = None
    thread_id: str | None = None
    images: list[str] | None = None
    model: str | None = None
    sandbox_mode: SandboxMode | None = None
    working_directory: str | None = None
    additional_directories: list[str] | None = None
    skip_git_repo_check: bool = False
    output_schema_file: str | None = None
    model_reasoning_effort: ModelReasoningEffort | None = None
    network_access_enabled: bool | None = None
    web_search_mode: WebSearchMode | None = None
    web_search_enabled: bool | None = None
    approval_policy: ApprovalMode | None = None


class CodexExec:
    def __init__(
        self,
        executable_path: str | None = None,
        env: dict[str, str] | None = None,
        config_overrides: CodexConfigObject | None = None,
    ) -> None:
        self._env_override = env
        self._executable_path = executable_path or find_codex_path(self._env_override)
        self._config_overrides = config_overrides

    def run(self, args: CodexExecArgs) -> Iterator[str]:
        command_args = ["exec", "--experimental-json"]

        if self._config_overrides:
            for override in serialize_config_overrides(self._config_overrides):
                command_args.extend(["--config", override])

        if args.base_url:
            command_args.extend(
                ["--config", f"openai_base_url={to_toml_value(args.base_url, 'openai_base_url')}"]
            )
        if args.model:
            command_args.extend(["--model", args.model])
        if args.sandbox_mode:
            command_args.extend(["--sandbox", args.sandbox_mode])
        if args.working_directory:
            command_args.extend(["--cd", args.working_directory])
        if args.additional_directories:
            for directory in args.additional_directories:
                command_args.extend(["--add-dir", directory])
        if args.skip_git_repo_check:
            command_args.append("--skip-git-repo-check")
        if args.output_schema_file:
            command_args.extend(["--output-schema", args.output_schema_file])
        if args.model_reasoning_effort:
            command_args.extend(
                ["--config", f'model_reasoning_effort="{args.model_reasoning_effort}"']
            )
        if args.network_access_enabled is not None:
            command_args.extend(
                [
                    "--config",
                    f"sandbox_workspace_write.network_access={_bool_to_toml(args.network_access_enabled)}",
                ]
            )
        if args.web_search_mode:
            command_args.extend(["--config", f'web_search="{args.web_search_mode}"'])
        elif args.web_search_enabled is True:
            command_args.extend(["--config", 'web_search="live"'])
        elif args.web_search_enabled is False:
            command_args.extend(["--config", 'web_search="disabled"'])
        if args.approval_policy:
            command_args.extend(["--config", f'approval_policy="{args.approval_policy}"'])
        if args.thread_id:
            command_args.extend(["resume", args.thread_id])
        if args.images:
            for image in args.images:
                command_args.extend(["--image", image])

        if self._env_override is None:
            env = dict(os.environ)
        else:
            env = dict(self._env_override)
        env.setdefault(INTERNAL_ORIGINATOR_ENV, PYTHON_SDK_ORIGINATOR)
        if args.api_key:
            env["CODEX_API_KEY"] = args.api_key

        process = subprocess.Popen(
            [self._executable_path, *command_args],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            env=env,
        )

        try:
            if process.stdin is None:
                raise RuntimeError("Child process has no stdin")
            process.stdin.write(args.input)
            process.stdin.close()

            if process.stdout is None:
                raise RuntimeError("Child process has no stdout")
            for line in process.stdout:
                yield line.rstrip("\n")

            return_code = process.wait()
            if return_code != 0:
                detail = ""
                if process.stderr is not None:
                    detail = process.stderr.read().strip()
                raise RuntimeError(f"Codex exec exited with code {return_code}: {detail}")
        finally:
            if process.stdout is not None:
                process.stdout.close()
            if process.stderr is not None:
                process.stderr.close()
            if process.poll() is None:
                process.kill()
                process.wait()


def serialize_config_overrides(config_overrides: CodexConfigObject) -> list[str]:
    overrides: list[str] = []
    flatten_config_overrides(config_overrides, "", overrides)
    return overrides


def flatten_config_overrides(
    value: CodexConfigValue,
    prefix: str,
    overrides: list[str],
) -> None:
    if not is_plain_object(value):
        if not prefix:
            raise TypeError("Codex config overrides must be a plain object")
        overrides.append(f"{prefix}={to_toml_value(value, prefix)}")
        return

    items = list(value.items())
    if not prefix and not items:
        return
    if prefix and not items:
        overrides.append(f"{prefix}={{}}")
        return

    for key, child in items:
        if not key:
            raise ValueError("Codex config override keys must be non-empty strings")
        path = f"{prefix}.{key}" if prefix else key
        if is_plain_object(child):
            flatten_config_overrides(child, path, overrides)
        else:
            overrides.append(f"{path}={to_toml_value(child, path)}")


def to_toml_value(value: CodexConfigValue, path: str) -> str:
    if isinstance(value, bool):
        return _bool_to_toml(value)
    if isinstance(value, str):
        return json.dumps(value)
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if not (value == value and value not in (float("inf"), float("-inf"))):
            raise ValueError(f"Codex config override at {path} must be a finite number")
        return str(value)
    if isinstance(value, list):
        rendered = [to_toml_value(item, f"{path}[{index}]") for index, item in enumerate(value)]
        return f"[{', '.join(rendered)}]"
    if is_plain_object(value):
        parts = []
        for key, child in value.items():
            if not key:
                raise ValueError("Codex config override keys must be non-empty strings")
            parts.append(f"{format_toml_key(key)} = {to_toml_value(child, f'{path}.{key}')}")
        return f"{{{', '.join(parts)}}}"
    raise TypeError(f"Unsupported Codex config override value at {path}: {type(value).__name__}")


def format_toml_key(key: str) -> str:
    if key.replace("_", "").replace("-", "").isalnum():
        return key
    return json.dumps(key)


def is_plain_object(value: object) -> bool:
    return isinstance(value, dict)


def _bool_to_toml(value: bool) -> str:
    return "true" if value else "false"
