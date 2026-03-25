from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Iterator

from .exec import CodexExec, CodexExecArgs
from .options import CodexOptions, ThreadOptions, TurnOptions
from .output_schema import create_output_schema_file
from .types import Input, RunResult, RunStreamedResult, ThreadEvent, ThreadItem, Usage


class Thread:
    def __init__(
        self,
        exec_client: CodexExec,
        options: CodexOptions,
        thread_options: ThreadOptions | None = None,
        thread_id: str | None = None,
    ) -> None:
        self._exec = exec_client
        self._options = options
        self._thread_options = thread_options or ThreadOptions()
        self._id = thread_id

    @property
    def id(self) -> str | None:
        return self._id

    def run_streamed(
        self,
        input: Input,
        turn_options: TurnOptions | None = None,
        *,
        output_schema: dict[str, object] | None = None,
    ) -> RunStreamedResult:
        resolved_turn_options = _resolve_turn_options(turn_options, output_schema)
        return RunStreamedResult(
            events=self._run_streamed_internal(input, resolved_turn_options)
        )

    def _run_streamed_internal(
        self,
        input: Input,
        turn_options: TurnOptions,
    ) -> Iterator[ThreadEvent]:
        schema_file = create_output_schema_file(turn_options.output_schema)
        prompt, images = normalize_input(input)
        options = self._thread_options
        generator = self._exec.run(
            CodexExecArgs(
                input=prompt,
                base_url=self._options.base_url,
                api_key=self._options.api_key,
                thread_id=self._id,
                images=images,
                model=options.model,
                sandbox_mode=options.sandbox_mode,
                working_directory=options.working_directory,
                additional_directories=options.additional_directories,
                skip_git_repo_check=options.skip_git_repo_check,
                output_schema_file=schema_file.schema_path,
                model_reasoning_effort=options.model_reasoning_effort,
                network_access_enabled=options.network_access_enabled,
                web_search_mode=options.web_search_mode,
                web_search_enabled=options.web_search_enabled,
                approval_policy=options.approval_policy,
            )
        )
        try:
            for item in generator:
                try:
                    parsed = json.loads(item)
                except json.JSONDecodeError as exc:
                    raise RuntimeError(f"Failed to parse item: {item}") from exc
                if not isinstance(parsed, dict):
                    raise RuntimeError(f"Expected event object, got {type(parsed).__name__}")
                event = parsed
                if event.get("type") == "thread.started":
                    thread_id = event.get("thread_id")
                    if isinstance(thread_id, str):
                        self._id = thread_id
                yield event
        finally:
            schema_file.cleanup()

    def run(
        self,
        input: Input,
        turn_options: TurnOptions | None = None,
        *,
        output_schema: dict[str, object] | None = None,
    ) -> RunResult:
        resolved_turn_options = _resolve_turn_options(turn_options, output_schema)
        items: list[ThreadItem] = []
        final_response = ""
        usage: Usage | None = None
        for event in self._run_streamed_internal(input, resolved_turn_options):
            event_type = event.get("type")
            if event_type == "item.completed":
                item = event.get("item")
                if isinstance(item, dict):
                    if item.get("type") == "agent_message":
                        text = item.get("text")
                        if isinstance(text, str):
                            final_response = text
                    items.append(item)
            elif event_type == "turn.completed":
                event_usage = event.get("usage")
                if isinstance(event_usage, dict):
                    usage = event_usage
            elif event_type == "turn.failed":
                error = event.get("error")
                if isinstance(error, dict):
                    message = error.get("message")
                    if isinstance(message, str):
                        raise RuntimeError(message)
                raise RuntimeError("Turn failed")
            elif event_type == "error":
                message = event.get("message")
                if isinstance(message, str):
                    raise RuntimeError(message)
                raise RuntimeError("Thread error")
        return RunResult(items=items, final_response=final_response, usage=usage)


def _resolve_turn_options(
    turn_options: TurnOptions | None,
    output_schema: dict[str, object] | None,
) -> TurnOptions:
    if turn_options is not None and output_schema is not None:
        raise ValueError("Pass either turn_options or output_schema, not both")
    if turn_options is not None:
        return turn_options
    return TurnOptions(output_schema=output_schema)


def normalize_input(input: Input) -> tuple[str, list[str]]:
    if isinstance(input, str):
        return input, []

    prompt_parts: list[str] = []
    images: list[str] = []
    for item in input:
        if not isinstance(item, Mapping):
            raise TypeError("Structured input items must be mappings")
        item_type = item.get("type")
        if item_type == "text":
            text = item.get("text")
            if not isinstance(text, str):
                raise TypeError("text input items must include a string text field")
            prompt_parts.append(text)
        elif item_type == "local_image":
            path = item.get("path")
            if not isinstance(path, str):
                raise TypeError("local_image input items must include a string path field")
            images.append(path)
        else:
            raise ValueError(f"Unsupported input item type: {item_type}")
    return "\n\n".join(prompt_parts), images
