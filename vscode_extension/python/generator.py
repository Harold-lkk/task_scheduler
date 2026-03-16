import json
import sys
import os

def generate_python_code(parsed_ast):
    imports = set()
    
    def walk_and_import(node):
        if not node:
            return
        meta = node.get('__meta', {})
        if meta.get('module') and meta.get('task_name'):
            mod = meta['module']
            task_cls = meta['task_name']
            
            # Handle dynamic custom tasks
            if task_cls == 'CUSTOM_PIPELINE':
                task_cls = node.get('config', {}).get('task_class_name', 'CustomTask')
                cfg_cls = f"{task_cls}Config"
                tmp_mod = f"projects.REPLACE_PROJECT.tasks"
                imports.add(f"from {tmp_mod} import {task_cls}{', ' + cfg_cls if cfg_cls else ''}")
            else:
                models = meta.get('models', {})
                model_imports = [m for m in models.values() if m]
                model_str = (", " + ", ".join(model_imports)) if model_imports else ""
                imports.add(f"from {mod} import {task_cls}{model_str}")
        
        config = node.get('config', {})
        for k, v in config.items():
            if isinstance(v, dict) and 'task_type' in v:
                walk_and_import(v)
            elif isinstance(v, list):
                for item in v:
                    if isinstance(item, dict) and 'task_type' in item:
                        walk_and_import(item)

    def render_node(node, indent_level=1):
        if not node:
            return "None"
            
        indent = "    " * indent_level
        inner_indent = "    " * (indent_level + 1)
        
        meta = node.get('__meta', {})
        task_cls = meta.get('task_name', node.get('task_type'))
        if task_cls == 'CUSTOM_PIPELINE':
            task_cls = node.get('config', {}).get('task_class_name', 'CustomTask')
        
        res = f"{task_cls}(\n"
        
        config = node.get('config', {})
        models = meta.get('models', {})
        
        for k, v in config.items():
            model_cls = models.get(k)
            if model_cls and isinstance(v, dict) and 'task_type' not in v:
                res += f"{inner_indent}{k}={model_cls}(\n"
                for sub_k, sub_v in v.items():
                    res += f"{inner_indent}    {sub_k}={render_value(sub_v, indent_level + 2)},\n"
                res += f"{inner_indent}),\n"
            else:
                res += f"{inner_indent}{k}={render_value(v, indent_level + 1)},\n"
            
        res += f"{indent})"
        return res

    def render_value(val, indent_level):
        if isinstance(val, dict) and 'task_type' in val:
            return render_node(val, indent_level)
        elif isinstance(val, list):
            items = [render_value(i, indent_level + 1) for i in val]
            indent = "    " * indent_level
            inner_indent = "    " * (indent_level + 1)
            return "[\n" + ",\n".join([f"{inner_indent}{item}" for item in items]) + f"\n{indent}]"
        elif isinstance(val, str):
            return f"'{val}'"
        elif val is None:
            return "None"
        elif isinstance(val, bool):
            return str(val)
        else:
            return str(val)

    walk_and_import(parsed_ast)
    
    code = ""
    for imp in sorted(list(imports)):
        code += imp + "\n"
    
    code += "\n\n"
    code += "tasks = " + render_node(parsed_ast, 0) + "\n"
    return code

if __name__ == "__main__":
    input_file = sys.argv[1]
    project_name = sys.argv[2] if len(sys.argv) > 2 else "unknown_project"
    with open(input_file, 'r') as f:
        ast = json.load(f)
    result_code = generate_python_code(ast)
    print(result_code.replace("projects.REPLACE_PROJECT.tasks", f"projects.{project_name}.tasks"))
