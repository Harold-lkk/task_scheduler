import sqlite3
import json
import sys
import os

workspace_root = sys.argv[1]
# Check workspace local first, if not found fallback to user home db
local_db = os.path.join(workspace_root, '.task_cache', 'pipeline_runs.db')
home_db = os.path.join(os.path.expanduser('~'), '.task_scheduler', 'pipeline_runs.db')

db_path = local_db if os.path.exists(local_db) else home_db

if not os.path.exists(db_path):
    print(json.dumps([]))
    sys.exit(0)

try:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.execute("SELECT id, pipeline_name, config_path, status, start_time, end_time FROM runs ORDER BY id DESC LIMIT 50")
    rows = [dict(r) for r in cur.fetchall()]
    print(json.dumps(rows))
except Exception as e:
    print(json.dumps([]))
