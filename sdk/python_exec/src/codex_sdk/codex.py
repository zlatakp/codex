from __future__ import annotations

from .exec import CodexExec
from .options import CodexOptions, ThreadOptions
from .thread import Thread


class Codex:
    def __init__(self, options: CodexOptions | None = None) -> None:
        self._options = options or CodexOptions()
        self._exec = CodexExec(
            executable_path=self._options.codex_path_override,
            env=self._options.env,
            config_overrides=self._options.config,
        )

    def start_thread(self, options: ThreadOptions | None = None) -> Thread:
        return Thread(self._exec, self._options, options)

    def resume_thread(self, thread_id: str, options: ThreadOptions | None = None) -> Thread:
        return Thread(self._exec, self._options, options, thread_id)
