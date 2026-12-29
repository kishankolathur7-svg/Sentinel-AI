
from pydantic import BaseModel, Field


class SafetyConfig(BaseModel):
    max_input_length: int = Field(default=10000, gt=0)
    max_output_length: int = Field(default=20000, gt=0)

    enable_prompt_injection_detection: bool = True
    enable_sensitive_data_detection: bool = True


safety_config = SafetyConfig()
