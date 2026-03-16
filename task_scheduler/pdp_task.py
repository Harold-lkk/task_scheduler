from pydantic import ConfigDict

import os
from typing import Dict, TypedDict, Union, Any, Optional
from pydantic import BaseModel, Field

from task_scheduler.util import create_object

from task_scheduler.cluster_task import ClusterConfig, ClusterTask
from task_scheduler.task import Task


class RunnerConfig(BaseModel):
    cfg_path: Optional[str] = None
    model_name: Optional[str] = None
    resume: bool = False
    work_dir: str = './work_dirs'
    mode: str = 'infer'
    update_runner: Dict[str, Any] = Field(default_factory=dict)


class MPLaunchConfig(BaseModel):
    num_processes: int = 1
    auto_resume: bool = False
    resume_times: int = 1


class PDPLocalTask(Task):
    def __init__(self, runner_config: RunnerConfig, mplaunch_config: Optional[MPLaunchConfig] = None):
        super().__init__()
        self.runner_config = runner_config
        self.mplaunch_config = mplaunch_config

    def execute(self, runner_config: Optional[RunnerConfig] = None, session_id: int = 0):
        # Merge logic
        merged_runner = self.runner_config.model_dump()
        if runner_config:
            merged_runner.update(runner_config.model_dump(exclude_unset=True))
        
        # logic using merged_runner dict
        if not self.mplaunch_config:
            from pdp.apis import run
            update_runner = merged_runner.pop('update_runner', {})
            run(**merged_runner, **update_runner)
        else:
            from pdp.clis.mp_launch import run

            cmds = [
                merged_runner['cfg_path'],
                '--model_name',
                merged_runner['model_name'],
                '--work_dir',
                merged_runner.get('work_dir', './work_dirs'),
                '--mode',
                merged_runner.get('mode', 'infer'),
            ]
            if merged_runner.get('resume', False):
                cmds.append('--resume')
            for key, value in merged_runner.get('update_runner', {}).items():
                cmds.append(f'--{key}')
                cmds.append(str(value))

            run(
                num_processes=self.mplaunch_config.num_processes,
                auto_resume=self.mplaunch_config.auto_resume,
                resume_times=self.mplaunch_config.resume_times,
                script_path='pdp_run',
                script_args=cmds,
            )


class PDPClusterTask(ClusterTask):

    def __init__(
        self, cluster_config: ClusterConfig, runner_config: RunnerConfig, mplaunch_config: Optional[MPLaunchConfig] = None
    ):
        super().__init__(cluster_config=cluster_config)
        self.runner_config = runner_config
        self.mplaunch_config = mplaunch_config

    def _build_cmd(self, runner_params: Dict):
        infer_cmds = f"pdp_run --cfg_path {runner_params['cfg_path']} --model_name {runner_params['model_name']} --work_dir {runner_params.get('work_dir', './work_dirs')} --mode {runner_params.get('mode', 'infer')}"
        if runner_params.get('resume', False):
            infer_cmds += ' --resume'
        for key, value in runner_params.get('update_runner', {}).items():
            infer_cmds += f' --{key} {value}'
        if not self.mplaunch_config:
            return infer_cmds
            
        cmds = f"mplaunch -n {self.mplaunch_config.num_processes} "
        if self.mplaunch_config.auto_resume:
            cmds += f" --auto-resume --resume-times {self.mplaunch_config.resume_times} "
        cmds += infer_cmds
        return cmds

    def execute(self, runner_config: Optional[RunnerConfig] = None, session_id: int = 0):
        # Merge logic
        _runner_params = self.runner_config.model_dump()
        if runner_config:
            _runner_params.update(runner_config.model_dump(exclude_unset=True))
            
        sft_cmd = self._build_cmd(_runner_params)
        return {
            'state': super().execute(ClusterConfig(cmd=sft_cmd), session_id=session_id),
            'runner_config': self.runner_config,
            'mplaunch_config': self.mplaunch_config,
        }

class MustFinishPDPClusterConfig(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)
    pdp_cluster_task: Union[Dict[str, Any], PDPClusterTask]
    max_retries: int = 10


class MustFinishPDPClusterTask(Task):
    def __init__(self, config: MustFinishPDPClusterConfig, **kwargs):
        super().__init__(**kwargs)
        self.config = config
        self.pdp_cluster_task: PDPClusterTask = create_object(config.pdp_cluster_task)
        self.max_retries = config.max_retries

    def execute(self, runner_config: Optional[RunnerConfig] = None, session_id: int = 0):
        result = self.pdp_cluster_task(runner_config, session_id=session_id)
        
        runner_cfg = result.get('runner_config')
        if not runner_cfg:
             # Fallback if somehow missing or dict
             runner_cfg = RunnerConfig(**result.get('runner_params', {}))

        save_path = os.path.join(
            runner_cfg.work_dir,
            runner_cfg.model_name,
            runner_cfg.model_name + '.jsonl',
        )
        retry_count = 0  # 设置最大重试次数
        while not os.path.exists(save_path) and retry_count < self.max_retries:
            retry_count += 1
            print(f'Retrying to find the file {save_path}, attempt {retry_count}/{self.max_retries}')
            
            # Create a new config with resume=True based on previous one
            runner_config_retry = runner_cfg.model_copy(update={'resume': True})
            result = self.pdp_cluster_task(runner_config_retry, session_id=session_id + retry_count)
            
        if not os.path.exists(save_path):
            raise FileNotFoundError(f'File {save_path} not found after {self.max_retries} attempts.')
        else:
            return result


if __name__ == '__main__':
    from .task import JsonStateDict

    state_dict = JsonStateDict('/fs-computility/llm/liukuikun/infrastructure/pdp/.task_cache/pdp_cluster')
    task = PDPClusterTask(
        runner_config=RunnerConfig(
            cfg_path='/fs-computility/llm/liukuikun/infrastructure/datacrafter/datacrafter/configs/eval/math_cpt_infer_and_eval_few_shot.py',
            model_name='test_local',
            mode='infer_and_validate',
        ),
        mplaunch_config=MPLaunchConfig(num_processes=8),
        cluster_config=ClusterConfig(
            job_name='test_cluster_cpt',
            partition='llmit',
            num_nodes=1,
            tasks_per_node=8,
            gpus_per_task=8,
            priority=6,
            image='fs-computility-cn-beijing.cr.volces.com/devinstance-archive/pppppm:dev',
            no_env=True,
            # preemptible=True,
        ),
    )
    task.load_state_dict(state_dict=state_dict)
    task(
        runner_config=RunnerConfig(
            update_runner={
                'inferencer.model.path': '/fs-computility/llm/shared/llmit_new/liukuikun/ckpt/official_Kepler_dense_8B_20241107a/Kepler_dense_8B_20241107a_stable_3_2_426000_0411rc12/20250508164824//hf-28500'
            }
        )
    )
