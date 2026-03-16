import sys
import json
import os
import importlib.util

def load_config(file_path, workspace_root):
    # 将依赖路径加入以支持原有业务动态包的引入
    sys.path.insert(0, workspace_root)
    projects_dir = os.path.join(workspace_root, 'projects')
    if os.path.exists(projects_dir):
        sys.path.insert(0, projects_dir)
        
    module_name = "temp_dynamic_loader"
    spec = importlib.util.spec_from_file_location(module_name, file_path)
    module = importlib.util.module_from_spec(spec)
    
    try:
        spec.loader.exec_module(module)
    except Exception as e:
        print(json.dumps({"error": f"Failed to execute Python config module: {e}"}))
        return
        
    # 读取你写死了业务骨架的 tasks 字典 或者 寻找继承了 BaseModel 的配置实例
    tasks_var = getattr(module, 'tasks', None)
    if not tasks_var:
        # Try to find a global instantiated Task object or a pipeline dict
        for name in dir(module):
            if name.startswith('__'): continue
            obj = getattr(module, name)
            from task_scheduler.task import Task
            if isinstance(obj, Task):
                tasks_var = obj
                break
            elif isinstance(obj, dict) and name == "pipeline":
                tasks_var = obj
                break
                
    if not tasks_var:
        print(json.dumps({"error": f"No pipeline 'tasks' variable or Task instance found in {file_path}."}))
        return

    from task_scheduler.task import Task

    def parse_obj(obj):
        if isinstance(obj, dict) and 'type' in obj:
            task_type = obj['type'].__name__ if hasattr(obj['type'], '__name__') else str(obj['type'])
            node = {
                "id": f"node_{id(obj)}", 
                "task_type": task_type,
                "config": {}
            }
            for k, v in obj.items():
                if k == 'type': continue
                if hasattr(v, 'model_dump'):
                    raw_cfg = v.model_dump()
                    node["config"][k] = {sub_k: parse_obj(sub_v) for sub_k, sub_v in raw_cfg.items()}
                elif hasattr(v, 'dict') and callable(getattr(v, 'dict')):
                    raw_cfg = v.dict()
                    node["config"][k] = {sub_k: parse_obj(sub_v) for sub_k, sub_v in raw_cfg.items()}
                elif isinstance(v, dict) and 'type' not in v:
                    node["config"][k] = {sub_k: parse_obj(sub_v) for sub_k, sub_v in v.items()}
                else:
                    node["config"][k] = parse_obj(v)
            return node
        
        # New mode: if object is a Task instance directly instantiated
        elif isinstance(obj, Task):
            task_type = obj.__class__.__name__
            node = {
                "id": f"node_{id(obj)}", 
                "task_type": task_type,
                "config": {}
            }
            # For real Task objects, we inspect __init__ arguments and fetch them from `__dict__` or similarly named fields
            import inspect
            try:
                sig = inspect.signature(obj.__init__)
                for param_name in sig.parameters.keys():
                    if param_name in ('self', 'args', 'kwargs'): continue
                    val = getattr(obj, param_name, None)
                    if hasattr(val, 'model_dump'):
                        raw_cfg = val.model_dump()
                        node['config'][param_name] = {sub_k: parse_obj(sub_v) for sub_k, sub_v in raw_cfg.items()}
                    elif hasattr(val, 'dict') and callable(getattr(val, 'dict')):
                        raw_cfg = val.dict()
                        node['config'][param_name] = {sub_k: parse_obj(sub_v) for sub_k, sub_v in raw_cfg.items()}
                    else:
                        node['config'][param_name] = parse_obj(val)
            except Exception:
                pass
            return node
            
        elif isinstance(obj, list):
            return [parse_obj(i) for i in obj]
        elif isinstance(obj, dict):
            return {k: parse_obj(v) for k, v in obj.items()}
        # 兼容无法直接识别的类为字符串传给前端
        elif hasattr(obj, '__class__') and not isinstance(obj, (int, float, str, bool, type(None))):
            return str(obj)
            
        return obj

    try:
        root_node = parse_obj(tasks_var)
        print(json.dumps({"rootNode": root_node}))
    except Exception as e:
        print(json.dumps({"error": f"Parse error AST: {e}"}))

if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(json.dumps({"error": "Missing Path arguments"}))
    else:
        load_config(sys.argv[1], sys.argv[2])
