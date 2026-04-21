from mythic_container.PayloadBuilder import *
from mythic_container.MythicCommandBase import *
from mythic_container.MythicRPC import *

import asyncio, pathlib, os, tempfile, base64, hashlib, json, re

from itertools import cycle

class WeeAgent(PayloadType):

    name = "WeeAgent"
    file_extension = "py"
    author = "@Yassine-elhammoumi"
    supported_os = [
        SupportedOS.Linux, SupportedOS.Windows 
    ]
    wrapper = False
    wrapped_payloads = []
    mythic_encrypts = True
    note = "Test Agent for a Linux and Windows"
    supports_dynamic_loading = True

    c2_profiles = ["http"]

    build_parameters = [
        BuildParameter(
            name="output",
            parameter_type=BuildParameterType.ChooseOne,
            description="Choose output format",
            choices=["py", "base64"],
            default_value="py"
        ),
        BuildParameter(
            name="python_version",
            parameter_type=BuildParameterType.ChooseOne,
            description="Choose Python version",
            choices=["Python 3.8", "Python 2.7"],
            default_value="Python 3.8"
        ),
        BuildParameter(
            name="https_check",
            parameter_type=BuildParameterType.ChooseOne,
            description="Verify HTTPS certificate (if HTTP, leave yes)",
            choices=["Yes", "No"],
            default_value="Yes"
        )
    ]


    agent_path = pathlib.Path(".") / "weeagent" / "mythic"
    agent_icon_path = agent_path / "weeagent.svg"
    agent_code_path = pathlib.Path(".") / "weeagent" / "agent_code"

    build_steps = [
        BuildStep(step_name="Gathering Files", step_description="Creating script payload")
    ]

    translation_container = None

    def getPythonVersionFile(self, directory, file):
        pyv = self.get_parameter("python_version")
        filename = ""
        if os.path.exists(os.path.join(directory, "{}.py".format(file))):
            #while we've specified a python version, this function is agnostic so just return the .py
            filename = os.path.join(directory, "{}.py".format(file))
        elif pyv == "Python 2.7":
            filename = os.path.join(directory, "{}.py2".format(file))
        elif pyv == "Python 3.8":
            filename = os.path.join(directory, "{}.py3".format(file))

        if not os.path.exists(filename) or not filename:
            return ""
        else:
            return filename

    def _read_file(self, path: str) -> str:
        with open(path, "r") as f:
            return f.read()

    def _apply_https_setting(self, base_code: str, profile_name: str) -> str:
        if self.get_parameter("https_check") != "No":
            return base_code.replace("#CERTSKIP", "")

        return base_code.replace("urlopen(req)", "urlopen(req, context=gcontext)").replace(
            "#CERTSKIP",
            """
        gcontext = ssl.create_default_context()
        gcontext.check_hostname = False
        gcontext.verify_mode = ssl.CERT_NONE\n"""
        )

    def _parse_transport_template(self, template_code: str) -> dict:
        parts = re.split(r"###\s*(IMPORTS|CLASS_FIELDS|FUNCTIONS|CONFIG)\s*###", template_code)
        sections = {"IMPORTS": "", "CLASS_FIELDS": "", "FUNCTIONS": "", "CONFIG": ""}
        for i in range(1, len(parts), 2):
            section_name = parts[i].strip()
            section_value = parts[i + 1]
            sections[section_name] = section_value.strip("\n")
        return sections

    def _validate_transport_template_format(self, profile_name: str, template_code: str):
        required = ["IMPORTS", "CLASS_FIELDS", "FUNCTIONS", "CONFIG"]
        markers = re.findall(r"###\s*(IMPORTS|CLASS_FIELDS|FUNCTIONS|CONFIG)\s*###", template_code)
        missing = [m for m in required if markers.count(m) == 0]
        duplicates = [m for m in required if markers.count(m) > 1]
        if missing or duplicates:
            details = []
            if missing:
                details.append("missing markers: {}".format(", ".join(missing)))
            if duplicates:
                details.append("duplicate markers: {}".format(", ".join(duplicates)))
            raise ValueError(
                "Transport template transport_{} has invalid section markers ({})".format(
                    profile_name,
                    "; ".join(details)
                )
            )

    def _validate_transport_sections(self, profile_name: str, sections: dict):
        required_non_empty = ["FUNCTIONS", "CONFIG"]
        missing = [s for s in required_non_empty if not sections.get(s, "").strip()]
        if missing:
            raise ValueError(
                "Transport template transport_{} is missing required non-empty sections: {}".format(
                    profile_name,
                    ", ".join(missing)
                )
            )

    def _validate_core_markers_replaced(self, base_code: str, profile_name: str):
        unresolved = [
            marker for marker in [
                "TRANSPORT_IMPORTS",
                "TRANSPORT_CLASS_FIELDS",
                "TRANSPORT_FUNCTIONS",
                "TRANSPORT_CONFIG",
            ]
            if marker in base_code
        ]
        if unresolved:
            raise ValueError(
                "Core template marker replacement failed for transport_{}; unresolved markers: {}".format(
                    profile_name,
                    ", ".join(unresolved)
                )
            )

    def _get_base_code_for_profile(self, profile_name: str) -> str:
        base_path = self.getPythonVersionFile(os.path.join(self.agent_code_path, "base_agent"), "base_agent_core")
        transport_path = self.getPythonVersionFile(os.path.join(self.agent_code_path, "base_agent"), f"transport_{profile_name}")
        if not base_path:
            raise ValueError("Missing base_agent_core template for selected python version")
        if not transport_path:
            raise ValueError("Missing transport template for profile {} and selected python version".format(profile_name))

        base_code = self._read_file(base_path)
        transport_template = self._read_file(transport_path)
        self._validate_transport_template_format(profile_name, transport_template)
        transport_sections = self._parse_transport_template(transport_template)
        self._validate_transport_sections(profile_name, transport_sections)

        base_code = base_code.replace("TRANSPORT_IMPORTS", transport_sections["IMPORTS"])
        base_code = base_code.replace("TRANSPORT_CLASS_FIELDS", transport_sections["CLASS_FIELDS"])
        base_code = base_code.replace("TRANSPORT_FUNCTIONS", transport_sections["FUNCTIONS"])
        base_code = base_code.replace("TRANSPORT_CONFIG", transport_sections["CONFIG"])
        self._validate_core_markers_replaced(base_code, profile_name)
        return base_code

    def _to_python_literal(self, value):
        if isinstance(value, str):
            return value
        return json.dumps(value).replace("false", "False").replace("true", "True").replace("null", "None")

    def _apply_c2_parameter_replacements(self, base_code: str, c2):
        params = c2.get_parameters_dict()
        replacements = {
            "callback_host": params.get("callback_host", ""),
            "callback_port": params.get("callback_port", ""),
            "post_uri": params.get("post_uri", ""),
            "get_uri": params.get("get_uri", ""),
            "query_path_name": params.get("query_path_name", ""),
            "proxy_host": params.get("proxy_host", ""),
            "proxy_user": params.get("proxy_user", ""),
            "proxy_pass": params.get("proxy_pass", ""),
            "proxy_port": params.get("proxy_port", ""),
            "callback_interval": params.get("callback_interval", ""),
            "callback_jitter": params.get("callback_jitter", ""),
            "killdate": params.get("killdate", ""),
            "AESPSK": params.get("AESPSK", {}),
            "encrypted_exchange_check": params.get("encrypted_exchange_check", ""),
            "HEADER_PLACEHOLDER": params.get("headers", {}),
        }

        for placeholder, value in replacements.items():
            if placeholder in base_code:
                base_code = base_code.replace(placeholder, self._to_python_literal(value))
        return base_code

    async def build(self) -> BuildResponse:
        # this function gets called to create an instance of your payload
        resp = BuildResponse(status=BuildStatus.Success)
        # create the payload
        build_msg = ""
        try:
            command_code = ""
            for cmd in self.commands.get_commands():
                command_path = self.getPythonVersionFile(self.agent_code_path, cmd)
                command_code += self._read_file(command_path) + "\n"

            selected_c2 = None
            for c2 in self.c2info:
                profile_name = c2.get_c2profile()["name"]
                if profile_name == "http":
                    selected_c2 = c2
                    break

            if selected_c2 is None:
                build_msg += "No supported C2 profile selected for {}.\n".format(self.name)
                resp.set_status(BuildStatus.Error)
                resp.build_stderr = "Error building payload: " + build_msg
                return resp

            profile_name = selected_c2.get_c2profile()["name"]
            base_code = self._get_base_code_for_profile(profile_name)


            base_code = self._apply_https_setting(base_code, profile_name)


            crypto_code = self._read_file(self.getPythonVersionFile(os.path.join(self.agent_code_path, "base_agent"), "crypto_lib"))

            base_code = base_code.replace("CRYPTO_HERE", crypto_code)
            base_code = base_code.replace("UUID_HERE", self.uuid)
            base_code = base_code.replace("#COMMANDS_HERE", command_code)

            base_code = self._apply_c2_parameter_replacements(base_code, selected_c2)

            if build_msg != "":
                resp.build_stderr = build_msg
                resp.set_status(BuildStatus.Error)

            await SendMythicRPCPayloadUpdatebuildStep(MythicRPCPayloadUpdateBuildStepMessage(
                PayloadUUID=self.uuid,
                StepName="Gathering Files",
                StepStdout="Found all files for payload",
                StepSuccess=True
            ))

            if self.get_parameter("output") == "base64":
                resp.payload = base64.b64encode(base_code.encode())
                resp.build_message = "Successfully Built"
            else:
                resp.payload = base_code.encode()
                resp.build_message = "Successfully built!"
        except Exception as e:
            resp.set_status(BuildStatus.Error)
            resp.build_stderr = "Error building payload: " + str(e)
        return resp
