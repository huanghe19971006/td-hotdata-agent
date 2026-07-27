from typing import Protocol


class LlmClient(Protocol):
    def chat(
        self,
        user_message: str,
        temperature: float = 0.7,
        top_p: float = 0.8,
        top_k: int = 40,
        max_output_tokens: int = 2048,
        system_prompt: str | None = None,
        response_mime_type: str | None = None,
    ) -> str:
        ...
