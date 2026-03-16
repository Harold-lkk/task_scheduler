from typing import TypedDict, Optional

from pydantic import BaseModel

from task_scheduler.cluster_task import ClusterConfig, ClusterTask


class SftConfig(BaseModel):
    model_path: str  # 模型的相对路径，
    dataset_path: str
    max_length: int
    chat_template: str
    global_batch_size: int
    lr: float
    lr_min: float
    work_dir: str
    cache: str
    tp_size: int = 1
    sp_size: int = 1
    selective_recompute: float = 0.0
    compile: bool = False
    file_pattern: Optional[str] = None
    dset_pack_level: str = 'soft'
    dset_formats: str = 'processed'
    num_workers: int = 8
    group_by_length: bool = True
    use_fa3: bool = False
    enable_fp8: bool = False
    checkpoint_interval: float = 0.2


class XpuyuSFTTask(ClusterTask):

    def __init__(self, sft_config: SftConfig, cluster_config: ClusterConfig = ClusterConfig(), **kwargs):
        super().__init__(cluster_config=cluster_config, **kwargs)
        self.sft_config = sft_config

    def execute(self, sft_config: Optional[SftConfig] = None, session_id: int = 0):
        _sft_config = self.sft_config.model_dump()
        if sft_config:
            _sft_config.update(sft_config.model_dump(exclude_unset=True))
        
        sft_cmd = self._build_cmd(_sft_config)
        return super().execute(ClusterConfig(cmd=sft_cmd), session_id=session_id)

    def _build_cmd(self, params: dict):
        cmds = (
            '/usr/local/bin/torchrun '
            '--nproc-per-node=8 '
            '--master_addr=${{MASTER_ADDR}} '
            '--master_port=${{MASTER_PORT}} '
            '--nnodes=${{WORLD_SIZE}} '
            '--node_rank=${{RANK}} '
            '-m xpuyu.tools.sft '
            '--llm {model_path} '
            '--chat-template {chat_template} '
            '--datasets {dataset_path} '
            '--file-pattern {file_pattern} '
            '--dset-cache-dir {cache} '
            '--dset-formats {dset_formats} '
            '--dset-pack-level soft '
            '--max-length {max_length} '
            '--tp-size {tp_size} '
            '--sp-size {sp_size} '
            '--global-batch-size {global_batch_size} '
            '--num-workers 8 '
            '--lr {lr} '
            '--lr-min {lr_min} '
            '--work-dir {work_dir} '
            '--checkpoint-interval {checkpoint_interval} '
            '--selective-recompute {selective_recompute}'
        )
        if params.get('compile'):
            cmds += ' --compile'
        if params.get('group_by_length'):
            cmds += ' --group-by-length'
        cmds = cmds.format(**params)
        return cmds


if __name__ == '__main__':
    from .task import JsonStateDict

    state_dict = JsonStateDict('/fs-computility/llm/liukuikun/infrastructure/pdp/.task_cache/sft_task')
    task = SFTTask(
        sft_config=SftConfig(
            model_path='/fs-computility/llm/shared/llmit_new/liukuikun/ckpt/official_Kepler_dense_8B_20241107a/Kepler_dense_8B_20241107a_stable_3_2_426000_0326rc1/20250326175314/hf-10000',
            dataset_path='/fs-computility/llm/shared/llmit_new/guyuzhe/data/exps/math_20250323rc7',
            tp_size=1,
            sp_size=1,
            max_length=32768,
            work_dir='/fs-computility/llm/liukuikun/infrastructure/pdp/cache-directory/test',
            global_batch_size=8,
            lr=4e-5,
            lr_min=4e-6,
            cache='/fs-computility/llm/shared/llmit_new/liukuikun/official_Kepler_dense_8B_20241107a/cache',
            file_pattern=r'.*/processed/.*\.jsonl',
            chat_template='internlm2',
        ),
        cluster_config=ClusterConfig(
            job_name='test_cluster_sft',
            partition='llmit',
            num_nodes=1,
            tasks_per_node=8,
            gpus_per_task=8,
            priority=6,
            image='fs-computility-cn-beijing.cr.volces.com/devinstance-archive/xpuyu:torch-2.6.0-0506',
            no_env=True,
        ),
    )
    task.load_state_dict(state_dict=state_dict)
    task()
