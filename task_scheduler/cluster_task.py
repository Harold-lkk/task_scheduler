import threading
import time
from typing import Dict, TypedDict, Optional
from pydantic import BaseModel

from clusterx import CLUSTER, CLUSTER_MAPPING
from clusterx.launcher.base import JobStatus

from task_scheduler.task import Task


class ClusterConfig(BaseModel):
    job_name: Optional[str] = None
    partition: Optional[str] = None
    cmd: Optional[str] = None
    num_nodes: Optional[int] = None
    tasks_per_node: Optional[int] = None
    gpus_per_task: Optional[int] = None
    cpus_per_task: Optional[int] = None
    memory_per_task: Optional[int] = None
    priority: Optional[int] = None
    retry: Optional[bool] = None
    image: Optional[str] = None
    data_sources: Optional[str] = None
    no_env: Optional[bool] = None
    preemptible: Optional[bool] = None


class ClusterTask(Task):
    def __init__(self, cluster_config: ClusterConfig = ClusterConfig(), **kw):
        super().__init__(**kw)
        self.client = CLUSTER_MAPPING[CLUSTER]['type']()
        self.cluster_config = cluster_config

        # session_id → (job_id, threading.Event)
        self._sessions: dict[str, tuple[str, threading.Event]] = {}
        self._lock = threading.Lock()

    # ---------- 主执行 ----------
    def execute(
        self,
        cluster_config: ClusterConfig = ClusterConfig(),
        session_id: str = '0',
    ) -> Dict:
        # Merge init config with runtime config
        # Pydantic models need dump to merge comfortably or use copy update
        merged_config = self.cluster_config.model_dump(exclude_unset=True)
        merged_config.update(cluster_config.model_dump(exclude_unset=True))
        
        params = CLUSTER_MAPPING[CLUSTER]['params'](**merged_config)

        status = self.client.run(params)
        job_id = status.job_id
        stop_ev = threading.Event()

        with self._lock:
            self._sessions[session_id] = (job_id, stop_ev)

        try:
            while not stop_ev.is_set():  # 轮询时检测
                info = self.client.get_job_info(job_id).status
                if info == JobStatus.SUCCEEDED:
                    break
                if info in (JobStatus.FAILED, JobStatus.STOPPED):
                    raise RuntimeError(info)
                time.sleep(10)

            return self.client.get_job_info(job_id).model_dump()

        finally:  # 始终释放
            self.cancel(session_id)  # 释放远端资源
            self._release(session_id)

    # ---------- 外部调用：取消指定会话 ----------
    def cancel(self, session_id: str | None = None):
        with self._lock:
            targets = [session_id] if session_id is not None else list(self._sessions)

        for sid in targets:
            self._cancel_one(sid)

    # ---------- 内部实现 ----------
    def _cancel_one(self, sid: str):
        with self._lock:
            pair = self._sessions.get(sid)
        if pair is None:  # 已经结束
            return
        job_id, ev = pair
        try:
            self.client.stop(job_id=job_id)  # 放掉远端资源
        except Exception:
            pass
        ev.set()  # 通知线程尽快返回

    def _release(self, sid: str):
        with self._lock:
            self._sessions.pop(sid, None)


class CancelClusterTask(Task):
    def __init__(self, task_id):
        super().__init__()
        self.task_id = task_id
        self.client = CLUSTER_MAPPING[CLUSTER]['type']()

    def execute(self, *args: str, session_id: int = 0, **kwargs) -> str:
        self.client.stop(job_id=self.task_id)
        return 'cancel success'


if __name__ == '__main__':
    from .task import JsonStateDict

    state_dict = JsonStateDict('/fs-computility/llm/liukuikun/infrastructure/pdp/.task_cache/cancel_cpt')
    task = ClusterTask({'cmd': "echo 'Hello, Cluster!'"})
    task.load_state_dict(state_dict)
    task()
