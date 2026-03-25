from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterator, Literal, TypeAlias, TypedDict, Union


class Usage(TypedDict):
    input_tokens: int
    cached_input_tokens: int
    output_tokens: int


class ThreadError(TypedDict):
    message: str


class AgentMessageItem(TypedDict):
    id: str
    type: Literal["agent_message"]
    text: str


class ReasoningItem(TypedDict):
    id: str
    type: Literal["reasoning"]
    text: str


class CommandExecutionItem(TypedDict, total=False):
    id: str
    type: Literal["command_execution"]
    command: str
    aggregated_output: str
    exit_code: int
    status: Literal["in_progress", "completed", "failed"]


class FileUpdateChange(TypedDict):
    path: str
    kind: Literal["add", "delete", "update"]


class FileChangeItem(TypedDict):
    id: str
    type: Literal["file_change"]
    changes: list[FileUpdateChange]
    status: Literal["completed", "failed"]


class McpToolCallError(TypedDict):
    message: str


class McpToolCallResult(TypedDict):
    content: list[Any]
    structured_content: Any


class McpToolCallItem(TypedDict, total=False):
    id: str
    type: Literal["mcp_tool_call"]
    server: str
    tool: str
    arguments: Any
    result: McpToolCallResult
    error: McpToolCallError
    status: Literal["in_progress", "completed", "failed"]


class WebSearchItem(TypedDict):
    id: str
    type: Literal["web_search"]
    query: str


class ErrorItem(TypedDict):
    id: str
    type: Literal["error"]
    message: str


class TodoItem(TypedDict):
    text: str
    completed: bool


class TodoListItem(TypedDict):
    id: str
    type: Literal["todo_list"]
    items: list[TodoItem]


ThreadItem: TypeAlias = Union[
    AgentMessageItem,
    ReasoningItem,
    CommandExecutionItem,
    FileChangeItem,
    McpToolCallItem,
    WebSearchItem,
    TodoListItem,
    ErrorItem,
]


class ThreadStartedEvent(TypedDict):
    type: Literal["thread.started"]
    thread_id: str


class TurnStartedEvent(TypedDict):
    type: Literal["turn.started"]


class TurnCompletedEvent(TypedDict):
    type: Literal["turn.completed"]
    usage: Usage


class TurnFailedEvent(TypedDict):
    type: Literal["turn.failed"]
    error: ThreadError


class ItemStartedEvent(TypedDict):
    type: Literal["item.started"]
    item: ThreadItem


class ItemUpdatedEvent(TypedDict):
    type: Literal["item.updated"]
    item: ThreadItem


class ItemCompletedEvent(TypedDict):
    type: Literal["item.completed"]
    item: ThreadItem


class ThreadErrorEvent(TypedDict):
    type: Literal["error"]
    message: str


ThreadEvent: TypeAlias = Union[
    ThreadStartedEvent,
    TurnStartedEvent,
    TurnCompletedEvent,
    TurnFailedEvent,
    ItemStartedEvent,
    ItemUpdatedEvent,
    ItemCompletedEvent,
    ThreadErrorEvent,
]


class TextInput(TypedDict):
    type: Literal["text"]
    text: str


class LocalImageInput(TypedDict):
    type: Literal["local_image"]
    path: str


UserInput: TypeAlias = Union[TextInput, LocalImageInput]
Input: TypeAlias = Union[str, list[UserInput]]


@dataclass(slots=True)
class RunResult:
    items: list[ThreadItem]
    final_response: str
    usage: Usage | None


@dataclass(slots=True)
class RunStreamedResult:
    events: Iterator[ThreadEvent]
