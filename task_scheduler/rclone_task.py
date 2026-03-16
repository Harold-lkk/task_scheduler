import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Dict, List, Literal, TypedDict, Optional
from pydantic import BaseModel, Field

from task_scheduler.task import Task


class RcloneConfig(BaseModel):
    source: Optional[str] = None
    destination: Optional[str] = None
    # 常用的传输选项
    transfers: Optional[int] = None  # 并行文件传输数量
    checkers: Optional[int] = None  # 并行检查器数量
    contimeout: Optional[str] = None  # 连接超时时间，如 "1m"
    timeout: Optional[str] = None  # IO 空闲超时时间，如 "5m"
    retries: Optional[int] = None  # 重试失败操作的次数
    low_level_retries: Optional[int] = None  # 低级别操作重试次数
    copy_links: Optional[bool] = None  # 跟踪符号链接并复制链接的目标
    multi_thread_streams: Optional[int] = None  # 每个文件使用的下载线程数量

    # 复制选项
    progress: Optional[bool] = None  # 显示进度
    update: Optional[bool] = None  # 仅更新目标文件
    immutable: Optional[bool] = None  # 不修改源文件
    no_traverse: Optional[bool] = None  # 不遍历目标目录
    no_check_dest: Optional[bool] = None  # 不检查目标目录

    # 过滤选项
    include: List[str] = Field(default_factory=list)  # 包含的文件/目录模式
    exclude: List[str] = Field(default_factory=list)  # 排除的文件/目录模式
    min_size: Optional[str] = None  # 最小文件大小，如 "10M"
    max_size: Optional[str] = None  # 最大文件大小，如 "1G"

    # 日志选项
    log_level: Optional[Literal['DEBUG', 'INFO', 'NOTICE', 'ERROR']] = None  # 日志级别
    stats: Optional[str] = None  # 状态更新间隔（如 "10s", "1m"）
    stats_file_name_length: Optional[int] = None  # 状态中显示的文件名长度

    # 额外标志
    extra_flags: List[str] = Field(default_factory=list)  # 其他未在上面列出的标志


class RcloneCopyTask(Task):
    def __init__(
        self,
        config: RcloneConfig,
        **task_kwargs: Any,
    ) -> None:
        super().__init__(**task_kwargs)
        self.config = config

    def _build_flags(self, params) -> List[str]:
        """将参数转换为rclone命令行标志"""
        flags = []

        # 需要时间单位的参数列表
        time_params = ['stats', 'contimeout', 'timeout']

        for key, value in params.items():
            if key in ('source', 'destination', 'extra_flags'):
                continue  # 这些在其他地方处理

            # 将下划线转换为连字符，rclone 使用连字符作为参数格式
            flag_key = key.replace('_', '-')

            # 处理需要时间单位的参数
            if key in time_params and value is not None and isinstance(value, (int, str)):
                # 如果值是整数或没有时间单位的字符串，自动添加"s"（秒）
                str_value = str(value)
                if str_value.isdigit():
                    value = f'{str_value}s'

            if isinstance(value, bool):
                if value:
                    flags.append(f'--{flag_key}')
            elif isinstance(value, list):
                for item in value:
                    flags.append(f'--{flag_key}={item}')
            elif value is not None:
                flags.append(f'--{flag_key}={value}')

        # 添加额外的自定义标志
        if 'extra_flags' in params:
            flags.extend(params['extra_flags'])

        return flags

    def execute(
        self,
        config: Optional[RcloneConfig] = None,
        session_id: int = 0,
    ) -> Dict[str, Any]:

        _params = self.config.model_dump(exclude_unset=True)
        if config:
            _params.update(config.model_dump(exclude_unset=True))
            
        cmd = ['rclone', 'copy', _params.pop('source'), _params.pop('destination')]
        cmd.extend(self._build_flags(_params))

        # 启动子进程执行rclone命令
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
            env=os.environ,
        )

        stdout_log: List[str] = []
        stderr_log: List[str] = []

        def _read_stream(stream, store: List[str]) -> None:
            for line in stream:
                store.append(line)
                print(line, end='')

        # 使用ThreadPoolExecutor管理输出流的读取
        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = {
                executor.submit(_read_stream, proc.stdout, stdout_log): 'stdout',
                executor.submit(_read_stream, proc.stderr, stderr_log): 'stderr',
            }

            for future in as_completed(futures):
                try:
                    future.result()
                except Exception as e:
                    print(f'Error reading {futures[future]}: {e}', file=sys.stderr)

        returncode = proc.wait()

        # 改进错误处理，提供更详细的错误信息
        if returncode != 0:
            stderr_content = ''.join(stderr_log)
            error_msg = f"rclone 命令失败 (退出码 {returncode}):\n命令: {' '.join(cmd)}\n错误输出:\n{stderr_content}"
            self.logger.error(error_msg)  # 使用 logger 记录详细错误

            raise subprocess.CalledProcessError(
                returncode=returncode,
                cmd=cmd,
                output=''.join(stdout_log),
                stderr=stderr_content,
            )

        return {
            'returncode': returncode,
            'stdout': ''.join(stdout_log),
            'stderr': ''.join(stderr_log),
            'command': cmd,  # 添加执行的命令以便追踪
        }


if __name__ == '__main__':
    # 示例用法
    from .task import JsonStateDict

    state_dict = JsonStateDict('/fs-computility/llm/liukuikun/infrastructure/pdp/.task_cache/rclone_test')
    task = RcloneCopyTask(
        params={
            'source': '/fs-computility/llm/shared/guyuzhe/data/exp/math_skill/2025-06-27/data/am_thinking_qwen30ba3b_filter/processed/sft_chat/filtered_am_thinking_qwen30ba3b_filter_validate.jsonl',
            'destination': 'volc-llmit:tos-sh-llm01/liukuikun/math_skill/2025_07_06/am_thinking_qwen30ba3b_filter_075_test2/',
            'transfers': 4,
            'checkers': 2,
            'contimeout': '1m',
            'timeout': '5m',
            'retries': 3,
            'low_level_retries': 10,
            'copy_links': True,
            'multi_thread_streams': 4,
            'progress': True,
            'log_level': 'INFO',
            'stats': '10s',
            'stats_file_name_length': 50,
            'include': ['*.txt', '*.jpg'],
            'exclude': ['*.tmp', '*.log'],
        }
    )
    task.load_state_dict(state_dict=state_dict)
    result = task(session_id=1)
    print(result)
