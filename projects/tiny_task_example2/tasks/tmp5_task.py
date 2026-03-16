from task_scheduler.task import Task
from pydantic import BaseModel, ConfigDict

class Tmp5TaskConfig(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)
    pass

class Tmp5Task(Task):
    def __init__(self, config: Tmp5TaskConfig, **kwargs):
        super().__init__(**kwargs)
        self.config = config


    def execute(self, *args, session_id: str | int = 0,  **kwargs):
        print(f"Executing custom task with config {self.config}")
        return "Success"
