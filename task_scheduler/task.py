import json
import os
import random
import weakref
from collections import OrderedDict
from typing import Any, Dict

from termcolor import COLORS, colored

from task_scheduler.logger import get_logger


class JsonStateDict:
    def __init__(self, cache_dir='.task_cache'):
        self.cache_dir = cache_dir
        os.makedirs(cache_dir, exist_ok=True)

    def _get_task_file_path(self, key: str) -> str:
        # """获取任务状态文件路径"""
        # 使用哈希来避免文件名过长或包含非法字符
        # safe_key = hashlib.md5(key.encode()).hexdigest()
        return os.path.join(self.cache_dir, f'task_{key}.json')

    def whether_finish(self, key: str) -> bool:
        """检查任务是否已完成"""
        task_file = self._get_task_file_path(key)
        if not os.path.exists(task_file):
            return False

        # 可选：验证文件内容是否有效
        try:
            with open(task_file, encoding='utf-8') as f:
                task_data = json.load(f)
            return 'output' in task_data
        except (json.JSONDecodeError, OSError):
            # 如果文件无法读取或解析，认为任务未完成
            return False

    def get(self, key: str) -> Any:
        """获取任务结果"""
        task_file = self._get_task_file_path(key)
        if not os.path.exists(task_file):
            raise KeyError(f'Task {key} does not exist')

        with open(task_file, encoding='utf-8') as f:
            try:
                task_data = json.load(f)
                if 'output' not in task_data:
                    raise KeyError(f'Task {key} has no output')
                return task_data['output']
            except json.JSONDecodeError:
                raise ValueError(f'Task file for {key} is corrupted')

    def set(self, key: str, value: Any) -> None:
        """设置任务结果"""
        task_file = self._get_task_file_path(key)

        # 保存任务数据
        task_data = {
            'output': value,
            'finish_time': str(__import__('datetime').datetime.now()),
            'original_key': key,  # 保存原始键以便于查询
        }

        with open(task_file, encoding='utf-8', mode='w') as f:
            json.dump(task_data, f, indent=2)

    def clear(self, key: str) -> bool:
        """清除任务结果"""
        task_file = self._get_task_file_path(key)

        if os.path.exists(task_file):
            os.remove(task_file)
            return True
        return False

    def list_tasks(self) -> list:
        """列出所有已完成的任务"""
        tasks = []
        for filename in os.listdir(self.cache_dir):
            if filename.startswith('task_') and filename.endswith('.json'):
                task_path = os.path.join(self.cache_dir, filename)
                try:
                    with open(task_path) as f:
                        task_data = json.load(f)
                    if 'original_key' in task_data:
                        tasks.append(task_data['original_key'])
                except (json.JSONDecodeError, OSError):
                    # 跳过无法读取的文件
                    continue
        return tasks

    def add_metadata(self, key: str, metadata: dict) -> None:
        """添加任务元数据"""
        task_file = self._get_task_file_path(key)
        if not os.path.exists(task_file):
            raise KeyError(f'Task {key} does not exist')

        with open(task_file, encoding='utf-8') as f:
            task_data = json.load(f)

        if 'metadata' not in task_data:
            task_data['metadata'] = {}

        # 更新元数据
        task_data['metadata'].update(metadata)

        with open(task_file, encoding='utf-8', mode='w') as f:
            json.dump(task_data, f, indent=2)

    def get_metadata(self, key: str) -> dict:
        """获取任务元数据"""
        task_file = self._get_task_file_path(key)
        if not os.path.exists(task_file):
            raise KeyError(f'Task {key} does not exist')

        with open(task_file, encoding='utf-8') as f:
            task_data = json.load(f)

        return task_data.get('metadata', {})


class Task:
    def __init__(self):
        self.logger = get_logger()
        self._color = {}

    def __call__(self, *args: Any, session_id: int = 0, **kwargs) -> str:
        key = f'{self.get_full_path()}_session_{session_id}'
        color = self._color.setdefault(key, random.choice(list(COLORS)))
        self.logger.info(colored(f'session id: {session_id}, task: {self.get_full_path()} Starting...', color))
        if self.state_dict.whether_finish(key):
            outputs = self.state_dict.get(key)
        else:
            outputs = self.execute(*args, session_id=session_id, **kwargs)
            self.state_dict.set(key, outputs)
        self.logger.info(colored(f'session id: {session_id}, task: {self.get_full_path()} Finished!', color))
        return outputs

    def execute(self, *args: str, session_id: int = 0, **kwargs) -> str:
        raise NotImplementedError('Task execute method not implemented')

    def __setattr__(self, __name: str, __value: Any) -> None:
        if isinstance(__value, Task):
            _tasks = getattr(self, '_tasks', OrderedDict())
            _tasks[__name] = __value
            super().__setattr__('_tasks', _tasks)

            __value._parent_ref = weakref.ref(self)
            __value._name_in_parent = __name
        super().__setattr__(__name, __value)

    def get_full_path(self):
        """从当前任务向上构建完整路径"""
        path_components = []
        current = self

        while current:
            if getattr(current, '_name_in_parent', None):
                path_components.append(current._name_in_parent)
            else:
                path_components.append('root')

            if getattr(current, '_parent_ref', None):
                current = current._parent_ref()
            else:
                current = None

        path_components.reverse()
        return '.'.join(path_components)

    def __repr__(self):
        def _rcsv_repr(task, n_indent=1):
            res = task.__class__.__name__
            modules = [
                f"{n_indent * '  '}({name}): {_rcsv_repr(task, n_indent + 1)}"
                for name, task in getattr(task, '_tasks', {}).items()
            ]
            if modules:
                res += '(\n' + '\n'.join(modules) + f'\n{(n_indent - 1) * "  "})'
            elif not res.endswith(')'):
                res += '()'
            return res

        return _rcsv_repr(self)

    def load_state_dict(self, state_dict: Dict[str, Any]) -> None:
        self.state_dict = state_dict
        for _, task in getattr(self, '_tasks', {}).items():
            task.load_state_dict(state_dict)

    def cancel(self, session_id: int = 0):
        pass
