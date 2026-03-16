import inspect
import json
import os
import sys
import importlib
import importlib.util
from typing import Any, Dict, Type, get_type_hints, Union, get_origin, get_args
import pkgutil

# Insert workspace root and projects dir to sys.path
workspace_root = sys.argv[1] if len(sys.argv) > 1 else os.getcwd()

local_hub = sys.argv[2] if len(sys.argv) > 2 else ''
global_hub = sys.argv[3] if len(sys.argv) > 3 else ''

sys.path.insert(0, workspace_root)

projects_dir = local_hub
if projects_dir and os.path.exists(projects_dir):
    sys.path.insert(0, projects_dir)

try:
    from task_scheduler.task import Task
    from pydantic import BaseModel
except ImportError as e:
    print(json.dumps({"error": f"Error importing core modules: {e}"}))
    sys.exit(1)

def is_task_subclass(cls):
    try:
        return inspect.isclass(cls) and issubclass(cls, Task)
    except Exception:
        return False

def analyze_task_init(task_cls):
    fields_info = {}
    try:
        init_signature = inspect.signature(task_cls.__init__)
    except Exception:
        return fields_info

    try:
        type_hints = get_type_hints(task_cls.__init__)
    except Exception:
        type_hints = {}

    for param_name, param in init_signature.parameters.items():
        if param_name in ('self', 'args', 'kwargs'):
            continue
        
        annotation = type_hints.get(param_name, param.annotation)
        
        has_default = param.default is not inspect.Parameter.empty
        default_val = param.default if has_default else None

        field_type = "string"
        is_task_ref = False
        target_type = "Any"
        schema = None
        model_class = None

        origin = get_origin(annotation)

        if annotation == inspect.Parameter.empty:
            if "task" in param_name.lower():
                is_task_ref = True
                field_type = "object"
            elif isinstance(default_val, int): field_type = "integer"
            elif isinstance(default_val, float): field_type = "number"
            elif isinstance(default_val, bool): field_type = "boolean"
        elif inspect.isclass(annotation) and issubclass(annotation, BaseModel):
            field_type = "pydantic_model"
            model_class = annotation.__name__
            try:
                schema = annotation.model_json_schema()
            except Exception:
                pass
        elif origin is dict or annotation is dict or annotation is Dict:
            if "task" in param_name.lower():
                is_task_ref = True
                field_type = "object"
            else:
                field_type = "object"
        elif inspect.isclass(annotation) and is_task_subclass(annotation):
            is_task_ref = True
            field_type = "object"
            target_type = annotation.__name__
        else:
            if annotation is int: field_type = "integer"
            elif annotation is float: field_type = "number"
            elif annotation is bool: field_type = "boolean"
            elif annotation is str: field_type = "string"

        fields_info[param_name] = {
            "type": field_type,
            "title": param_name,
            "is_task_reference": is_task_ref,
            "target_task_type": target_type,
            "schema": schema,
            "model_class": model_class,
            "default": default_val if type(default_val) in (int, float, bool, str) else None
        }

    return fields_info

def scan_builtin_tasks():
    tasks_found = []
    try:
        import task_scheduler
        pkg_path = os.path.dirname(task_scheduler.__file__)
        for _, module_name, is_pkg in pkgutil.iter_modules([pkg_path]):
            try:
                module = importlib.import_module(f"task_scheduler.{module_name}")
                for name, obj in inspect.getmembers(module):
                    if is_task_subclass(obj) and obj.__module__ == f"task_scheduler.{module_name}":
                        config_info = analyze_task_init(obj)
                        tasks_found.append({
                            "task_name": name,
                            "module": f"{task_scheduler.__name__}.{module_name}",
                            "doc": inspect.getdoc(obj),
                            "config_schema": None,
                            "config_analysis": config_info,
                            "file_path": getattr(module, '__file__', '')
                        })
            except Exception as e:
                print(f"WARN: Skipping builtin module {module_name} due to error: {e}", file=sys.stderr)
    except ImportError as e:
        print(f"WARN: task_scheduler could not be imported natively: {e}", file=sys.stderr)
    return tasks_found

def scan_file_for_configs(file_path, module_prefix=""):
    configs = []
    if not os.path.exists(file_path):
        return configs
    
    # Check if this file defines a `tasks = dict(...)` variable or a configuration model
    if local_hub and file_path.startswith(local_hub):
        rel_path = os.path.relpath(file_path, local_hub)
    else:
        rel_path = os.path.relpath(file_path, local_hub)
        if rel_path.startswith('projects/'):
            rel_path = rel_path[len('projects/'):]
    
    module_name = module_prefix + rel_path.replace('/', '.').replace('.py', '')
    sys.path.insert(0, os.path.dirname(file_path))
    try:
        spec = importlib.util.spec_from_file_location(module_name, file_path)
        if spec and spec.loader:
            module = importlib.util.module_from_spec(spec)
            sys.modules[module_name] = module
            spec.loader.exec_module(module)
            
            # If the file defines a `tasks` dict variable, then it's a valid pipeline config file.
            if hasattr(module, 'tasks') and isinstance(getattr(module, 'tasks'), dict):
                configs.append({
                    "config_name": "Pipeline Tasks Variable",
                    "module": module_name,
                    "schema": None,
                    "file_path": file_path
                })
            else:
                # Fallback to looking for BaseModel configurations
                for name, obj in inspect.getmembers(module):
                    if inspect.isclass(obj) and issubclass(obj, BaseModel) and obj is not BaseModel:
                        if obj.__module__ == module_name:
                            configs.append({
                                "config_name": name,
                                "module": module_name,
                                "schema": obj.model_json_schema(),
                                "file_path": file_path
                            })
    except Exception as e:
        print(f"WARN: Skipping config scanning in {file_path} due to error: {e}", file=sys.stderr)
    sys.path.pop(0)
    return configs

def scan_directory(directory, base_module=""):
    tasks_found = []
    for root, _, files in os.walk(directory):
        if '__pycache__' in root or '/.' in root:
            continue
        for file in files:
            if not file.endswith('.py') or file == '__init__.py':
                continue
            file_path = os.path.join(root, file)
            rel_path = os.path.relpath(file_path, directory)
            module_name = base_module + rel_path.replace('/', '.').replace('.py', '')
            sys.path.insert(0, directory)
            try:
                spec = importlib.util.spec_from_file_location(module_name, file_path)
                if spec and spec.loader:
                    module = importlib.util.module_from_spec(spec)
                    sys.modules[module_name] = module
                    spec.loader.exec_module(module)
                    for name, obj in inspect.getmembers(module):
                        if is_task_subclass(obj) and obj.__module__ == module_name:
                            config_info = analyze_task_init(obj)
                            tasks_found.append({
                                "task_name": name,
                                "module": module_name,
                                "doc": inspect.getdoc(obj),
                                "config_schema": None,
                                "config_analysis": config_info,
                                "file_path": file_path
                            })
            except Exception as e:
                print(f"WARN: Skipping {file_path} due to error: {e}", file=sys.stderr)
            sys.path.pop(0)
    return tasks_found

def main():
    all_tasks = scan_builtin_tasks()
    project_configs = []
    project_meta = []
    
    # 动态扫描 project 目录下的各自项目
    if local_hub and os.path.exists(local_hub):
        projects_dir = local_hub
    else:
        projects_dir = local_hub
        
    if os.path.exists(projects_dir):
        for proj_folder in os.listdir(projects_dir):
            proj_path = os.path.join(projects_dir, proj_folder)
            if os.path.isdir(proj_path):
                # 尝试读取README以供UI展示
                readme_info = "No description provided."
                readme_path = os.path.join(proj_path, 'README.md')
                if os.path.exists(readme_path):
                    with open(readme_path, 'r', encoding='utf-8') as f:
                        readme_info = f.read(300) + ("..." if os.path.getsize(readme_path) > 300 else "")

                config_file_guess = os.path.join(proj_path, 'config.py')
                if not os.path.exists(config_file_guess):
                    for f in os.listdir(proj_path):
                        if f.endswith('_config.py'):
                            config_file_guess = os.path.join(proj_path, f)
                            break
                            
                project_meta.append({
                    "name": proj_folder,
                    "type": "Local",
                    "readme": readme_info,
                    "config_file": config_file_guess if os.path.exists(config_file_guess) else None
                })

                # 扫描项目的 task
                tasks_dir = os.path.join(proj_path, 'tasks')
                if os.path.exists(tasks_dir):
                    all_tasks.extend(scan_directory(tasks_dir, base_module=f"{proj_folder}.tasks."))
                
                # 读取 pipeline config
                config_file = os.path.join(proj_path, 'config.py')
                if not os.path.exists(config_file):
                    for f in os.listdir(proj_path):
                        if f.endswith('_config.py'):
                            config_file = os.path.join(proj_path, f)
                            break
                            
                project_configs.extend(scan_file_for_configs(config_file, module_prefix=f"{proj_folder}."))

    # 我们将不再直接扫描Hub中的组件去放到左侧边栏
    # 因为现在的 Share Hub 将作为完整的 Git 裸仓库 (Bare Repository)
    # 用户应当先从 Hub 页面 Clone Repository 到本地 Projects 下使用

    # deduplicate tasks if scanned multiple times due to symlinks/paths
    unique_tasks = {}
    for t in all_tasks:
        key = f"{t['module']}.{t['task_name']}"
        if key not in unique_tasks:
            unique_tasks[key] = t

    print(json.dumps({
        "tasks": list(unique_tasks.values()),
        "project_configs": project_configs,
        "project_meta": project_meta
    }, default=str))

if __name__ == "__main__":
    main()
