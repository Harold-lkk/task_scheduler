from typing import TypedDict, Optional, List, Union

from pydantic import BaseModel

from task_scheduler.cluster_task import ClusterConfig, ClusterTask
import sys

class XtunerRLConfig(BaseModel):
    run_train_sh_path: str = "/mnt/shared-storage-user/llmit/user/liujiangning/projects/crg_rl_projects/src/lagent_rl/scripts/s2_preview_rlvr/run_train_s1_1_async2_new.sh"
    cfg_path: str = "/mnt/shared-storage-user/llmit/user/liujiangning/projects/crg_rl_projects/src/lagent_rl/scripts/s2_preview_rlvr/rl_task_config.py"
    model_path: str
    dataset_path: str
    work_dir: str

class XtunerRLTask(ClusterTask):

    def __init__(self, rl_config: XtunerRLConfig, cluster_config: ClusterConfig = ClusterConfig(), **kwargs):
        super().__init__(cluster_config=cluster_config, **kwargs)
        self.rl_config = rl_config

    def execute(self, rl_config: Optional[XtunerRLConfig] = None, session_id: int = 0):
        _rl_config = self.rl_config.model_dump()
        if rl_config:
            _rl_config.update(rl_config.model_dump(exclude_unset=True))

        rl_cmd = self._build_cmd(_rl_config)
        return super().execute(ClusterConfig(cmd=rl_cmd), session_id=session_id)

    def _build_cmd(self, params: dict):
        cmds = (
            'bash {run_train_sh_path} '
            '{cfg_path} '
            '{model_path} '
            '{dataset_path} '
            '{work_dir} '
        )
        cmds = cmds.format(**params)
        return cmds


if __name__ == '__main__':
    from task_scheduler.task import JsonStateDict

    state_dict = JsonStateDict('/mnt/shared-storage-user/llmit/user/liujiangning/task_scheduler_hub/.task_cache/rl_task')
    task = XtunerRLTask(
        rl_config=XtunerRLConfig(
            model_path='/mnt/shared-storage-user/puyudelivery/user/puyudilivery/ckpts/xtuner_saved_model/interns1_1_mini_official/interns1_1_mini_sft_based_cpt_bs512_epoch1_maxlr3e-5_minlr1e-6_max16k-hf/20260207101512/hf-4374',
            dataset_path='/mnt/shared-storage-user/llmit/user/liujiangning/projects/crg_rl_projects/src/lagent_rl/work_dir/deepvision_avgpass_0.2_0.4.json',
            work_dir='/mnt/shared-storage-user/llmit1/user/liujiangning/exp/s2_preview/rl/work_dirs/interns2_preview_grpo_deepvision_rl0310rc1_avgpass_02_04',
        ),
        cluster_config=ClusterConfig(
            job_name="task_scheduler_rl_test",
            # partition="llmit_gpu",
            # project_name="ailab-llmit",
            cmd=None,
            num_nodes=1,
            tasks_per_node=1,
            gpus_per_task=8,
            cpus_per_task=16*8,
            memory_per_task=200*8,
            priority=9,
            retry=False,
            image="registry.h.pjlab.org.cn/ailab-puyu/xpuyu:torch-2.7.0-076676dd-0708",
            data_sources=None,
            no_env=True
        ),
    )
    task.load_state_dict(state_dict=state_dict)
    task()

