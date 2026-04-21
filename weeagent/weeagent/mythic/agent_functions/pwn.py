from mythic_container.MythicCommandBase import *
from mythic_container.MythicRPC import *


class PwnArguments(TaskArguments):
    def __init__(self, command_line, **kwargs):
        super().__init__(command_line, **kwargs)
        self.args = []

    async def parse_arguments(self):
        pass

class PwnCommand(CommandBase):
    cmd = "pwn"
    needs_admin = False
    help_cmd = "pwn"
    description = "This exploits cve_2025_27591 to elevate privileges"
    version = 1
    author = "@Yassine-elhammoumi"
    attackmapping = ["T1068"]
    argument_class = PwnArguments
    attributes = CommandAttributes(
        supported_python_versions=["Python 2.7", "Python 3.8"],
        supported_os=[ SupportedOS.Linux ]
    )

    async def create_tasking(self, task: MythicTask) -> MythicTask:
        task.display_params = "CVE-2025-27591"

        await MythicRPC().create_message(
            task_id=task.Task.ID,
            message="[i] Attempting privilege escalation via Below (CVE-2025-27591)"
        )
        return task

    async def process_response(self, task: PTTaskMessageAllData, response: any) -> PTTaskProcessResponseMessageResponse:
        output = response.get("output", "")
        resp = PTTaskProcessResponseMessageResponse(TaskID=task.Task.ID, Success=True)
        resp.UserOutput = output
        return resp
