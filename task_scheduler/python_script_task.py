import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field

from task_scheduler.task import Task


def is_executable(script_path):
    # Check if the script exists and is executable
    return not os.path.isfile(script_path) and shutil.which(script_path) is not None


class PythonScriptConfig(BaseModel):
    script_path: str
    script_args: List[str] = Field(default_factory=list)
    script_kwargs: Dict[str, Any] = Field(default_factory=dict)


class PythonScriptTask(Task):
    def __init__(
        self,
        config: PythonScriptConfig,
        **task_kwargs: Any,
    ) -> None:
        super().__init__(**task_kwargs)
        self.script_path = config.script_path
        self.script_args = config.script_args
        self.script_kwargs = config.script_kwargs

    def execute(
        self,
        *positional_args: str,
        session_id: int = 0,
        **runtime_kwargs: Any,
    ) -> Dict[str, Any]:
        # 构建命令行
        if is_executable(self.script_path):
            cmd = [self.script_path]
        else:
            cmd = [sys.executable, self.script_path]

        cmd += list(positional_args) if positional_args else self.script_args
        merged_kwargs = {**self.script_kwargs, **runtime_kwargs}
        for k, v in merged_kwargs.items():
            cmd += [f'--{k}', str(v)]

        # 启动子进程
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
            env={**os.environ, 'PYTHONUNBUFFERED': '1'},
        )

        stdout_log: List[str] = []
        stderr_log: List[str] = []

        def _read_stream(stream, store: List[str]) -> None:
            for line in stream:
                store.append(line)
                print(line, end='')

        # 使用 ThreadPoolExecutor 管理两个流的读取任务
        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = {
                executor.submit(_read_stream, proc.stdout, stdout_log): 'stdout',
                executor.submit(_read_stream, proc.stderr, stderr_log): 'stderr',
            }
            # 等待所有线程完成
            for future in as_completed(futures):
                # 如果读取过程中抛错，可以在这里捕获并处理
                try:
                    future.result()
                except Exception as e:
                    # 记录或重新抛出
                    print(f'Error reading {futures[future]}: {e}', file=sys.stderr)

        returncode = proc.wait()

        if returncode != 0:
            raise subprocess.CalledProcessError(
                returncode=returncode,
                cmd=cmd,
                output=''.join(stdout_log),
                stderr=''.join(stderr_log),
            )

        return {
            'returncode': returncode,
            'stdout': ''.join(stdout_log),
            'stderr': ''.join(stderr_log),
        }


if __name__ == '__main__':
    from .task import JsonStateDict

    state_dict = JsonStateDict('/fs-computility/llm/liukuikun/infrastructure/pdp/.task_cache/python_script_task')
    task = PythonScriptTask(
        script_path='/fs-computility/llm/liukuikun/infrastructure/pdp/tests/demo.py', script_kwargs=dict(n=10)
    )
    task.load_state_dict(state_dict=state_dict)
    task(session_id=3)
