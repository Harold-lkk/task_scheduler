import os
import sqlite3
from datetime import datetime

import fire
from benedict import benedict
from task_scheduler.util import create_object

from task_scheduler.config import Config, to_native_types
from task_scheduler.task import JsonStateDict

def init_db(db_path):
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.execute('''CREATE TABLE IF NOT EXISTS runs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        pipeline_name TEXT,
        config_path TEXT,
        status TEXT,
        start_time TEXT,
        end_time TEXT
    )''')
    return conn

def run(cfg_path: str, task_name: str, work_dir='./.task_cache', db_path: str = None, session_id: int = 0, **update_tasks):

    # Initialize task cache dir if not exists
    if not os.path.exists(work_dir):
        os.makedirs(work_dir)

    # Database Initialization (Fall back to user home if not provided)
    if not db_path:
        db_path = os.path.join(os.path.expanduser('~'), '.task_scheduler', 'pipeline_runs.db')
        
    conn = init_db(db_path)
    cursor = conn.cursor()
    start_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cursor.execute("INSERT INTO runs (pipeline_name, config_path, status, start_time) VALUES (?, ?, ?, ?)", 
                   (task_name, cfg_path, 'Running ⏳', start_time))
    run_id = cursor.lastrowid
    conn.commit()

    try:
        cfg = Config.fromfile(cfg_path)
        if isinstance(cfg.tasks, dict):
            
            tasks_cfg = cfg.tasks.copy()
            if update_tasks:
                tasks_cfg = benedict(tasks_cfg) 
                for keypath, value in update_tasks.items():
                    tasks_cfg[keypath] = value
                
            tasks_cfg = to_native_types(tasks_cfg)
            
            tasks = create_object(tasks_cfg)
        else:
            tasks = create_object(cfg.tasks)
        state_dict = JsonStateDict(os.path.join(work_dir, task_name))
        tasks.load_state_dict(state_dict=state_dict)
        
        # Execute Tasks
        tasks(session_id=session_id)
        
        # Mark Success
        cursor.execute("UPDATE runs SET status = ?, end_time = ? WHERE id = ?", 
                       ('Success ✅', datetime.now().strftime("%Y-%m-%d %H:%M:%S"), run_id))
    except Exception as e:
        # Mark Failed
        cursor.execute("UPDATE runs SET status = ?, end_time = ? WHERE id = ?", 
                       (f'Failed ❌ ({str(e)[:50]}...)', datetime.now().strftime("%Y-%m-%d %H:%M:%S"), run_id))
        conn.commit()
        raise e
    finally:
        conn.commit()
        conn.close()


def main():
    fire.Fire(run)


if __name__ == '__main__':
    run("/mnt/shared-storage-user/llmit/user/liukuikun/workspace/task_scheduler/projects/tiny_task_example/config.py", "tiny_test_pipeline")
