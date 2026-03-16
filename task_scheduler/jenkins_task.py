# copy from: https://gitlab.pjlab.org.cn/internlm/ddm_sync/-/tree/main/ddm_sync/utils
import threading
import time
from typing import Any, Dict, TypedDict, cast

import jenkinsapi
from httpx import ConnectTimeout, ReadTimeout
from jenkinsapi.constants import (
    RESULTSTATUS_FAILED,
    RESULTSTATUS_FAILURE,
    STATUS_ABORTED,
    STATUS_ERROR,
    STATUS_FAIL,
    STATUS_PASSED,
    STATUS_SUCCESS,
)
from jenkinsapi.jenkins import Jenkins, Job
from jenkinsapi.job import Build
from jenkinsapi.queue import QueueItem

from task_scheduler.task import Task
from task_scheduler.logger import get_logger
from pydantic import BaseModel, Field

logger = get_logger()

FAILED_STATUS_SET = {STATUS_FAIL, STATUS_ERROR, STATUS_ABORTED, RESULTSTATUS_FAILED, RESULTSTATUS_FAILURE}
SUCCESS_STATUS_SET = {STATUS_SUCCESS, STATUS_PASSED}


# NOTE: 这是一个很长的故事... 阿里云的客户端部署在一台 ecs 上，而这台 ecs 无法直接被公网访问，而是通过映射的方式提供了公网可访问的地址。
# 创建 Jenkins 客户端对象时，传入的是映射后的，公网可访问的地址。然后 Jenkins 客户端内部存储的 Job 是 ecs 的内网地址。调用 Jenkins 方法时
# 默认会往内网发请求，导致无法访问。因此，我们需要重写 Jenkins 客户端的 Job 类，将内网地址替换为公网地址。
class PatchedJob(Job):
    def __init__(self, url: str, name: str, jenkins_obj: 'Jenkins') -> None:
        url = url.replace('47.100.122.236:40005', '47.100.3.155:40005')
        super().__init__(url, name, jenkins_obj)

    @staticmethod
    def get_full_name_from_url_and_baseurl(url, baseurl):
        res = Job.get_full_name_from_url_and_baseurl(url, baseurl)
        return res.replace('47.100.122.236:40005', '47.100.3.155:40005')

    def get_build_dict(self):
        ret = super().get_build_dict()
        return {k: v.replace('47.100.122.236:40005', '47.100.3.155:40005') for k, v in ret.items()}


jenkinsapi.jenkins.Job = PatchedJob
jenkinsapi.jobs.Job = PatchedJob


class JenkinsInitConfig(BaseModel):
    baseurl: str
    username: str
    password: str
    lazy: bool
    ssl_verify: bool
    timeout: int


class JenkinsRunConfig(BaseModel):
    job_name: str
    parameters: Dict[str, Any]
    retry: int = 1


class JenkinsTask(Task):
    def __init__(self, init_config: JenkinsInitConfig, run_config: JenkinsRunConfig, **kwargs):
        super().__init__(**kwargs)
        self.init_config = init_config
        self.client = Jenkins(
            **init_config.model_dump(),
        )
        self.run_config = run_config
        self._sessions: dict[str, tuple[str, threading.Event]] = {}
        self._lock = threading.Lock()

    def execute(self, run_config: JenkinsRunConfig = None, session_id: int = 0) -> str:
        # 触发 Jenkins 任务
        queue_item: None | QueueItem = None
        
        merged_run = self.run_config.model_dump()
        if run_config:
            merged_run.update(run_config.model_dump(exclude_unset=True))
            
        job_name = merged_run['job_name']
        parameters = merged_run['parameters']
        retry = merged_run['retry']
        stop_ev = threading.Event()

        while retry > 0:
            try:
                job = self.client.get_job(job_name)
                queue_item = job.invoke(build_params=parameters)

            except (ReadTimeout, ConnectTimeout):
                # 如果发生超时错误，继续等待
                retry -= 1
                logger.debug(f'Failed to trigger jobs for parameters: {parameters}. Retrying... {retry} retries left.')
                time.sleep(2)  # 等待 2 秒后再检查
            except Exception as e:
                # 捕获其他可能的异常
                retry -= 1
                logger.debug(f'Unexpected error occurred: {e}. Retrying... {retry} retries left.')
                time.sleep(2)  # 等待 2 秒后再检查
            else:
                logger.info(f'Triggered Jenkins job {job_name} for parameters: {parameters}')
                break

        if retry == 0:
            logger.error(f'Failed to trigger Jenkins job {job_name} for parameters: {parameters}')
            raise RuntimeError(f'Failed to trigger Jenkins job {job_name} for parameters: {parameters}')

        quque_item = cast(QueueItem, queue_item)

        while quque_item.is_queued():
            quque_item.poll()
            time.sleep(2)

        build: Build = quque_item.get_build()
        with self._lock:
            self._sessions[session_id] = (build, stop_ev)
        logger.info(f'Build #{build.get_number()} start building!')
        try:
            quque_item.block_until_complete()
            build.poll()
            build_status = build.get_status()

            if build_status in SUCCESS_STATUS_SET:
                logger.info(f'Build {build.get_number()} completed with result: {build_status}')
                return dict(
                    state=build_status,
                    console_output=build.get_console(),
                    init_config=self.init_config,
                    run_config=merged_run,
                )

            elif build_status in FAILED_STATUS_SET:
                logger.error(f'Build {build.get_number()} failed with result: {build_status}')
                raise RuntimeError(f'Build {build.get_number()} failed with result: {build_status}')
            else:
                logger.error(f'Unexpected build status for {parameters}: {build_status}')
                raise RuntimeError(f'Unexpected build status for {parameters}: {build_status}')
        finally:
            self.stop(session_id)  # 确保在任务完成后释放资源

    def stop(self, session_id: str):
        with self._lock:
            pair = self._sessions.get(session_id)
        if pair is None:
            logger.warning(f'No session found with ID {session_id}.')
            return
        build, stop_ev = pair
        try:
            build.stop()
            logger.info(f'Build #{build.get_number()} has been stopped.')
        except Exception as e:
            logger.error(f'Failed to stop build #{build.get_number()}: {e}')
        stop_ev.set()


if __name__ == '__main__':
    from .task import JsonStateDict

    state_dict = JsonStateDict('/fs-computility/llm/liukuikun/infrastructure/pdp/.task_cache/jenkins_task')
    task = JenkinsTask(
        init_config=JenkinsInitConfig(baseurl='http://47.100.3.155:40005', username='dev', password='123456'),
        run_config=JenkinsRunConfig(
            job_name='http:/47.100.3.155:40005/api_start',
            parameters={
                'owner': 'liukuikun',
                'model_abbr': 'base01_d029026_fix0626_s1_s2merge_lr8e_5_512gpus_bf16_64k',
                'model_path': '/cpfs01/shared/alillm_h1/caomaosong/xpuyu/save/qwen3/235b/base01_d029026_fix0626_s1_s2merge_lr8e_5_512gpus_bf16_64k',
                'backend': 'lmdeploy',
                'gpu_num': 8,
                'post_cli': '--backend pytorch --session-len 65536  --chat-template internvl2_5 --log-level INFO ',
                'infer_worker_nums': 1,
                'litellm_url': 'http://10.128.4.225:4000/v1',
                'litellm_aksk': 'sk-admin',
                'workspace_id': 'ws7aeo7cd0ymnqrn',
            },
            retry=1,
        ),
    )
    task.load_state_dict(state_dict)
    outputs = task.execute(session_id=1)
