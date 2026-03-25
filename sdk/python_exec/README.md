# Codex Python SDK

Python equivalent of [`sdk/typescript`](../typescript), wrapping `codex exec`
and exchanging JSONL events over stdin/stdout.

## Install

```bash
cd sdk/python_exec
python3 -m pip install -e .
```

This SDK is a thin wrapper around a local `codex` binary. It does not depend on
any sibling Python runtime package in this repo.

The CLI is resolved in this order:

1. `codex_path_override`
2. `CODEX_BIN`
3. repo-local `codex-rs/target/debug/codex`
4. `codex` on `PATH`

You can still pass `codex_path_override` explicitly to point at a specific
`codex` binary.

## Authentication

If your installed `codex` CLI is already signed in with ChatGPT, you do not
need to pass an API key to this SDK.

- Omit `api_key` from `CodexOptions` to let the CLI use its existing login.
- If your parent process sets `OPENAI_API_KEY` or `CODEX_API_KEY` but you want
  to keep using the CLI's ChatGPT login, pass a custom `env` dict that omits
  those variables.

Example:

```python
import os

from codex_sdk import Codex, CodexOptions


env = dict(os.environ)
env.pop("OPENAI_API_KEY", None)
env.pop("CODEX_API_KEY", None)

codex = Codex(
    CodexOptions(
        # Optional. Useful on macOS when you want to target the app-bundled CLI explicitly.
        codex_path_override="/Applications/Codex.app/Contents/Resources/codex",
        env=env,
    )
)
```

## Quickstart

```python
from codex_sdk import Codex

codex = Codex()
thread = codex.start_thread()
turn = thread.run("Diagnose the test failure and propose a fix")

print(turn.final_response)
print(turn.items)
```

## Streaming responses

```python
from codex_sdk import Codex

codex = Codex()
thread = codex.start_thread()
stream = thread.run_streamed("Diagnose the test failure and propose a fix")

for event in stream.events:
    if event["type"] == "item.completed":
        print(event["item"])
```

## Structured output

```python
schema = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "status": {"type": "string", "enum": ["ok", "action_required"]},
    },
    "required": ["summary", "status"],
    "additionalProperties": False,
}

from codex_sdk import TurnOptions

turn = thread.run(
    "Summarize repository status",
    turn_options=TurnOptions(output_schema=schema),
)
print(turn.final_response)
```

## Images

```python
turn = thread.run(
    [
        {"type": "text", "text": "Describe these screenshots"},
        {"type": "local_image", "path": "./ui.png"},
    ]
)
```
