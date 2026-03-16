from task_scheduler.task import Task
from pydantic import BaseModel, ConfigDict

class Tmp1TaskConfig(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)
    num: int 

class Tmp1Task(Task):
    def __init__(self, config: Tmp1TaskConfig, step:int, **kwargs):
        super().__init__(**kwargs)
        self.config = config


    def execute(self, *args, session_id: str | int = 0,  **kwargs):
        print(f"Executing custom task with config {self.config}")
        return "Success"
