from task_scheduler.task import Task
from pydantic import BaseModel, ConfigDict
from typing import Union, Dict, Any
from task_scheduler.util import create_object
class Tmp6TaskInitConfig(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)
    num: int 
    name: str
    
class Tmp6Task(Task):
    def __init__(self, sub_task1: Task, sub_task2: Task, init_config: Tmp6TaskInitConfig, **kwargs):
        super().__init__(**kwargs)
        self.sub_task1 = create_object(sub_task1)
        self.sub_task2 = create_object(sub_task2)
        self.init_config = init_config

    def execute(self, *args, session_id: str | int = 0,  **kwargs):
        print(f"Executing custom task with sub_task1 {self.sub_task1} and sub_task2 {self.sub_task2}")
        return "Success"
