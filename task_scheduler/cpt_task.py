import os
import time
from concurrent.futures import CancelledError, Future, ThreadPoolExecutor
from typing import Any, Dict, TypedDict, Optional

from pydantic import BaseModel

from task_scheduler.util import create_object
from task_scheduler.cluster_task import ClusterConfig, ClusterTask
from task_scheduler.task import Task


class CPTConfig(BaseModel):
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
    group_by_length: bool = False
    use_fa3: bool = False
    enable_fp8: bool = False
    checkpoint_interval: float = 0.2
    total_step: int = 10000
    resume: bool = False


class CPTTask(ClusterTask):

    def __init__(self, cpt_config: CPTConfig, cluster_config: ClusterConfig = ClusterConfig()):
        super().__init__(cluster_config=cluster_config)
        self.cpt_config = cpt_config

    def execute(self, cpt_config: Optional[CPTConfig] = None, session_id: int = 0):
        _cpt_config = self.cpt_config.model_dump()
        if cpt_config:
            _cpt_config.update(cpt_config.model_dump(exclude_unset=True))
        
        cpt_cmd = self._build_cmd(_cpt_config)
        return super().execute(ClusterConfig(cmd=cpt_cmd), session_id=session_id)

    def _build_cmd(self, params: dict):
        cmds = (
            'export USE_TRITON_KERNEL=1 && '
            r"export PYTHONPATH='/fs-computility/llm/liukuikun/infrastructure/xpuyu/':\$PYTHONPATH  && "
            'export XTUNER_LOAD_PARALLEL=GPU && '
            'cd /fs-computility/llm/liukuikun/infrastructure/ && zsh && '
            'source /fs-computility/llm/liukuikun/.zshrc && '
            'conda activate xpuyu && '
            'torchrun '
            '--nproc-per-node=8 '
            '--master_addr=${{MASTER_ADDR}} '
            '--master_port=${{MASTER_PORT}} '
            '--nnodes=${{WORLD_SIZE}} '
            '--node_rank=${{RANK}} '
            'xpuyu/tools/math_cpt_streaming.py '
            '--llm {model_path} '
            '--chat-template {chat_template} '
            '--datasets {dataset_path} '
            '--file-pattern {file_pattern} '
            '--dset-cache-dir {cache} '
            '--dset-formats {dset_formats} '
            '--dset-pack-level hard '
            '--max-length {max_length} '
            '--tp-size {tp_size} '
            '--sp-size {sp_size} '
            '--global-batch-size {global_batch_size} '
            '--total-step {total_step} '
            '--num-workers 1 '
            '--global-pack --seed 1 --checkpoint-max-keep 100 '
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


def find_latest_timestamp(work_dir):
    # Initialize variables to keep track of the latest timestamp and its corresponding directory
    latest_timestamp = None

    # Iterate over all files and directories in the specified directory
    for entry in os.listdir(work_dir):
        full_path = os.path.join(work_dir, entry)

        # Check if the entry is a directory
        if os.path.isdir(full_path):
            try:
                # Try to interpret the directory name as a timestamp
                from datetime import datetime

                timestamp = datetime.strptime(entry, '%Y%m%d%H%M%S')

                # Update the latest timestamp and directory if this one is more recent
                if latest_timestamp is None or timestamp > latest_timestamp:
                    latest_timestamp = timestamp
            except ValueError:
                # If conversion fails, skip this entry
                continue

    if latest_timestamp is not None:
        latest_timestamp = latest_timestamp.strftime('%Y%m%d%H%M%S')

    return latest_timestamp


# ---------- 工具函数 ----------
def _find_latest_ckpt(ckpt_dir: str) -> tuple[int, str | None]:
    """返回最新 step 号和 ckpt 路径；找不到则 (0, None)"""
    latest_step, latest_path = 0, None
    if not os.path.exists(ckpt_dir):
        return latest_step, latest_path

    for name in os.listdir(ckpt_dir):
        if not name.startswith('hf-'):
            continue
        try:
            step_str = name.split('-')[1]
            step = int(step_str)
        except (IndexError, ValueError):
            continue
        if os.path.exists(os.path.join(ckpt_dir, f'ckpt-{step_str}')) and step > latest_step:
            latest_step, latest_path = step, os.path.join(ckpt_dir, name)
    return latest_step, latest_path


class CPTAndEvalTask(Task):
    def __init__(
        self,
        pretrain_task: Dict,
        eval_task: Dict,
        eval_interval_step: int = 300,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.cpt_task: CPTTask = create_object(pretrain_task)
        self.eval_task: Task = create_object(eval_task)
        self.eval_interval_step = eval_interval_step

    def execute(self, session_id: str = '0', **kwargs) -> Dict[int, Any]:
        """
        同时启动 CPT 预训练与周期性 Eval；当 CPT 完结后：
        1) 再扫描一次最终 ckpt（防止漏最后一个）
        2) 等待所有已提交的 Eval 全部执行完
        返回 {step_number: eval_result | None | Exception}
        """
        eval_futs: dict[int, Future] = {}
        processed_steps: set[int] = set()
        collected: Dict[int, Any] = {}

        cpt_sid = f'{session_id}_cpt'
        # Updated to use cpt_config (Pydantic model)
        ckpt_base = self.cpt_task.cpt_config.work_dir
        poll = 5  # s

        def _maybe_submit_eval(step: int, ckpt_path: str):
            if ckpt_path and step % self.eval_interval_step == 0 and step not in processed_steps:
                fut = ex.submit(
                    self.eval_task,
                    model_checkpoint=ckpt_path,
                    session_id=f'{session_id}_eval_{step}',
                )
                eval_futs[step] = fut
                processed_steps.add(step)

        with ThreadPoolExecutor(max_workers=4, thread_name_prefix='cpt_eval') as ex:

            # ---------- 1) 提交 CPT ----------
            cpt_future = ex.submit(self.cpt_task, session_id=cpt_sid)

            try:
                # ---------- 2) 训练进行时：持续扫描 ckpt ----------
                while not cpt_future.done():
                    ts_dir = find_latest_timestamp(ckpt_base)
                    if ts_dir:
                        ckpt_root = os.path.join(ckpt_base, ts_dir)
                        step, ckpt_path = _find_latest_ckpt(ckpt_root)
                        _maybe_submit_eval(step, ckpt_path)
                    time.sleep(poll)

                cpt_future.result()

                ts_dir = find_latest_timestamp(ckpt_base)
                if ts_dir:
                    step, ckpt_path = _find_latest_ckpt(os.path.join(ckpt_base, ts_dir))
                    _maybe_submit_eval(step, ckpt_path)

                for fut in eval_futs.values():
                    fut.result()  # 若内部抛错，将在下一步捕获
            except Exception as e:
                self.cpt_task.cancel(cpt_sid)
                for step in list(eval_futs):
                    self.eval_task.cancel(f'{session_id}_eval_{step}')
                    eval_futs[step].cancel()
                raise e
            finally:
                # ---------- 6) 无论如何都释放资源 ----------
                self.cpt_task.cancel(cpt_sid)
                for step in list(eval_futs):
                    self.eval_task.cancel(f'{session_id}_eval_{step}')
                    eval_futs[step].cancel()

        # ---------- 7) 收集 Eval 结果 ----------
        for step, fut in eval_futs.items():
            try:
                collected[step] = fut.result()
            except CancelledError:
                collected[step] = None
            except Exception as e:
                collected[step] = e

        return collected


if __name__ == '__main__':
    from .pdp_task import MPLaunchConfig, PDPClusterTask, RunnerConfig
    from .task import JsonStateDict

    state_dict = JsonStateDict(cache_dir='/fs-computility/llm/liukuikun/infrastructure/pdp/.task_cache')
    task = CPTAndEvalTask(
        pretrain_task=CPTTask(
            cpt_config=CPTConfig(
                model_path='/fs-computility/llm/shared/lvhaijun/develop_model_convert_hf/official_Kepler_dense_8B_20241107a_stable_3_2_426000_open_source_hf',
                dataset_path='/fs-computility/llm/shared/liujiangning/data/pretrain_processed/data_curation/unified_finemath3plus_dedup_urls_skill2OlympiadHardSamplesSkills_retrieved_top0d1_intra_topk30_olympiad',
                tp_size=1,
                sp_size=1,
                max_length=32768,
                work_dir='/fs-computility/llm/liukuikun/infrastructure/pdp/cache-directory/test',
                global_batch_size=8,
                lr=4e-5,
                lr_min=4e-6,
                checkpoint_interval=1,
                cache='/fs-computility/llm/shared/llmit_new/liukuikun/official_Kepler_dense_8B_20241107a/cache',
                chat_template='internlm2',
                total_step=5,
                resume=True,
            ),
            cluster_config=ClusterConfig(
                job_name='test_cluster_cpt',
                partition='llmit',
                num_nodes=1,
                tasks_per_node=8,
                gpus_per_task=8,
                priority=6,
                image='fs-computility-cn-beijing.cr.volces.com/devinstance-archive/pppppm:dev',
                no_env=True,
                preemptible=False,
            ),
        ),
        eval_task=PDPClusterTask(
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
        ),
        eval_interval_step=1,
    )
    task.load_state_dict(state_dict)
    task()
