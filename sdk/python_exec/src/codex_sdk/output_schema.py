from __future__ import annotations

import json
import shutil
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path


@dataclass(slots=True)
class OutputSchemaFile:
    schema_path: str | None
    cleanup: Callable[[], None]


def create_output_schema_file(schema: object) -> OutputSchemaFile:
    if schema is None:
        return OutputSchemaFile(schema_path=None, cleanup=lambda: None)

    if not isinstance(schema, dict):
        raise TypeError("output_schema must be a plain JSON object")

    schema_dir = Path(tempfile.mkdtemp(prefix="codex-output-schema-"))
    schema_path = schema_dir / "schema.json"

    def cleanup() -> None:
        shutil.rmtree(schema_dir, ignore_errors=True)

    try:
        schema_path.write_text(json.dumps(schema), encoding="utf-8")
    except Exception:
        cleanup()
        raise

    return OutputSchemaFile(schema_path=str(schema_path), cleanup=cleanup)
