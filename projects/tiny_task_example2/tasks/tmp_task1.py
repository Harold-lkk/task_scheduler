from task_scheduler.task import Task
from pydantic import BaseModel, ConfigDict

class TmpTask1Config(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)
    num: int 

class TmpTask1(Task):
    def __init__(self, config: TmpTask1Config, **kwargs):
        super().__init__(**kwargs)
        self.config = config

    def execute(self, *args, session_id: str | int = 0,  **kwargs):
        print(f"Executing custom task with config {self.config}")
        return "Success"
