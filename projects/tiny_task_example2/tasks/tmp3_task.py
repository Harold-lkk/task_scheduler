from task_scheduler.task import Task
from pydantic import BaseModel, ConfigDict

class Tmp3TaskConfig(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)
    num: int

class Tmp3Task(Task):
    def __init__(self, config: Tmp3TaskConfig, sub_task: Task, **kwargs):
        super().__init__(**kwargs)
        self.config = config
        self.sub_task = sub_task

    def execute(self, *args, session_id: str | int = 0,  **kwargs):
        print(f"Executing custom task with config {self.config}")
        return "Success"
