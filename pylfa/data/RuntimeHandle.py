from dataclasses import dataclass

@dataclass
class RuntimeHandle:
    manager: any
    runtime: any
    input_handler: any
