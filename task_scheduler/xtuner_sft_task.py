from typing import TypedDict, Optional, List, Union

from pydantic import BaseModel

from task_scheduler.cluster_task import ClusterConfig, ClusterTask
import sys

class XtunerSFTConfig(BaseModel):
    run_train_sh_path: str = "/mnt/shared-storage-user/llmit/user/liujiangning/projects/crg_rl_projects/src/lagent_rl/scripts/s2_preview_sft/sft_intern_s1_vl_entrypoint.sh"
    cfg_path: str = "/mnt/shared-storage-user/llmit/user/liujiangning/projects/crg_rl_projects/src/lagent_rl/scripts/s2_preview_sft/sft_task_config.py"
    model_path: str
    dataset_path: str
    work_dir: str
    tokenizer_cache_dir: str

class XtunerSFTTask(ClusterTask):

    def __init__(self, sft_config: XtunerSFTConfig, cluster_config: ClusterConfig = ClusterConfig(), **kwargs):
        super().__init__(cluster_config=cluster_config, **kwargs)
        self.sft_config = sft_config

    def execute(self, sft_config: Optional[XtunerSFTConfig] = None, session_id: int = 0):
        _sft_config = self.sft_config.model_dump()
        if sft_config:
            _sft_config.update(sft_config.model_dump(exclude_unset=True))
        
        sft_cmd = self._build_cmd(_sft_config)
        return super().execute(ClusterConfig(cmd=sft_cmd), session_id=session_id)

    def _build_cmd(self, params: dict):
        cmds = (
            'bash {run_train_sh_path} '
            '{cfg_path} '
            '{model_path} '
            '{dataset_path} '
            '{work_dir} '
            '{tokenizer_cache_dir} '
        )
        cmds = cmds.format(**params)
        return cmds


if __name__ == '__main__':
    from task_scheduler.task import JsonStateDict

    state_dict = JsonStateDict('/mnt/shared-storage-user/llmit/user/liujiangning/task_scheduler_hub/.task_cache/sft_task')
    task = XtunerSFTTask(
        sft_config=XtunerSFTConfig(
            model_path='/mnt/shared-storage-user/puyudelivery/user/puyudilivery/ckpts/xtuner_saved_model/interns1_1_mini_official/interns1_1_mini_cpt_based_mlp_warmup_bs512_epoch1_maxlr2e-5_minlr2e-6_max16k-hf/20260203162506/hf-23818',
            dataset_path='/mnt/shared-storage-user/llmit/user/liujiangning/projects/crg_rl_projects/src/lagent_rl/scripts/s2_preview_sft/interns1_1_base02_20260120b_tiny.json',
            work_dir='/mnt/shared-storage-user/llmit1/user/liujiangning/exp/s2_preview/sft/work_dirs/s2_preview_sft_tiny',
            tokenizer_cache_dir='/mnt/shared-storage-user/llmit1/user/liujiangning/xtuner_tokenizer_cache_dir/s2_preview_sft_tiny',
        ),
        cluster_config=ClusterConfig(
            job_name="task_scheduler_sft_test",
            # partition="llmit_gpu",
            # project_name="ailab-llmit",
            cmd=None,
            num_nodes=8,
            tasks_per_node=8,
            gpus_per_task=8,
            cpus_per_task=16*8,
            memory_per_task=200*8,
            priority=9,
            retry=False,
            image="registry.h.pjlab.org.cn/ailab-llmrazor-llmrazor_gpu/xtuner_tmp:pt26_20251111_dea98b8_grouped_router_topk1_addoss",
            data_sources=None,
            no_env=True
        ),
    )
    task.load_state_dict(state_dict=state_dict)
    task()

