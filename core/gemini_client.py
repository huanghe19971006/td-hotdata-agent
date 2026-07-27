import json
import logging
from pathlib import Path
from typing import Optional

import vertexai
from google.auth.exceptions import RefreshError
from google.auth.transport.requests import AuthorizedSession, Request
from google.oauth2 import service_account
from requests import HTTPError
from vertexai.generative_models import GenerationConfig, GenerativeModel

from config.settings import LoggingConfig, VertexConfig


logger = logging.getLogger(__name__)


class GeminiClient:
    def __init__(
        self,
        service_account_path: Optional[str] = None,
        model_name: Optional[str] = None,
        region: Optional[str] = None,
    ):
        self.service_account_path = service_account_path or VertexConfig.SERVICE_ACCOUNT_PATH
        self.model_name = model_name or VertexConfig.CURRENT_MODEL
        self.region = region or VertexConfig.VERTEX_AI_REGION
        self.credentials = None
        self.model = None
        self.project_id = None
        self.initialized = False

        self._initialize()

    @staticmethod
    def _compose_prompt(user_message: str, system_prompt: Optional[str] = None) -> str:
        prompt = user_message
        if system_prompt:
            prompt = f"[SYSTEM]\n{system_prompt}\n\n[USER]\n{user_message}"
        return prompt

    @staticmethod
    def _truncate_for_log(value: str) -> str:
        limit = max(0, LoggingConfig.AI_IO_MAX_CHARS)
        if limit == 0 or len(value) <= limit:
            return value
        omitted = len(value) - limit
        return f"{value[:limit]}\n... [truncated {omitted} chars]"

    def _log_ai_io(self, *, stage: str, prompt: str, response_text: str) -> None:
        if not LoggingConfig.AI_IO_ENABLED:
            return

        logger.info(
            "Gemini %s\nmodel=%s\nprompt=\n%s\nresponse=\n%s",
            stage,
            self.model_name,
            self._truncate_for_log(prompt),
            self._truncate_for_log(response_text),
        )

    def _initialize(self) -> None:
        service_account_path = Path(self.service_account_path).expanduser()
        if not service_account_path.exists():
            raise FileNotFoundError(f"Service Account file not found: {service_account_path}")

        self.credentials = service_account.Credentials.from_service_account_file(
            str(service_account_path),
            scopes=["https://www.googleapis.com/auth/cloud-platform"],
        )

        with service_account_path.open("r", encoding="utf-8") as file:
            service_account_payload = json.load(file)

        project_id = service_account_payload.get("project_id")
        if not project_id:
            raise ValueError("Missing project_id in Service Account JSON")
        self.project_id = project_id

        try:
            self.credentials.refresh(Request())
        except RefreshError as exc:
            service_account_email = service_account_payload.get("client_email", "unknown")
            raise RuntimeError(
                "Failed to refresh Google OAuth credentials. "
                f"Service account: {service_account_email}; project: {project_id}; "
                f"reason: {exc}"
            ) from exc

        vertexai.init(
            project=project_id,
            location=self.region,
            credentials=self.credentials,
        )

        self.model = GenerativeModel(self.model_name)
        self.initialized = True

    def chat(
        self,
        user_message: str,
        temperature: float = 0.7,
        top_p: float = 0.8,
        top_k: int = 40,
        max_output_tokens: int = 2048,
        system_prompt: Optional[str] = None,
        response_mime_type: Optional[str] = None,
    ) -> str:
        if not self.initialized or not self.model:
            raise RuntimeError("Gemini client is not initialized")

        generation_config = GenerationConfig(
            temperature=temperature,
            top_p=top_p,
            top_k=top_k,
            max_output_tokens=max_output_tokens,
            response_mime_type=response_mime_type,
        )

        prompt = self._compose_prompt(user_message, system_prompt)

        response = self.model.generate_content(
            prompt,
            generation_config=generation_config,
        )
        response_text = getattr(response, "text", "") or ""
        self._log_ai_io(stage="chat", prompt=prompt, response_text=response_text)
        return response_text

    def grounded_search(
        self,
        user_message: str,
        temperature: float = 0.2,
        top_p: float = 0.8,
        top_k: int = 40,
        max_output_tokens: int = 4096,
        system_prompt: Optional[str] = None,
        response_mime_type: Optional[str] = "application/json",
    ) -> tuple[str, list[dict[str, str]]]:
        if not self.initialized or not self.model:
            raise RuntimeError("Gemini client is not initialized")

        generation_config = GenerationConfig(
            temperature=temperature,
            top_p=top_p,
            top_k=top_k,
            max_output_tokens=max_output_tokens,
            response_mime_type=response_mime_type,
        )
        prompt = self._compose_prompt(user_message, system_prompt)

        if not self.credentials or not self.project_id:
            raise RuntimeError("Gemini client credentials are not initialized")

        session = AuthorizedSession(self.credentials)
        endpoint_region = self.region or "us-central1"
        endpoint = (
            f"https://{endpoint_region}-aiplatform.googleapis.com/v1/"
            f"projects/{self.project_id}/locations/{endpoint_region}/publishers/google/"
            f"models/{self.model_name}:generateContent"
        )
        payload = {
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": prompt}],
                }
            ],
            "generationConfig": {
                "temperature": temperature,
                "topP": top_p,
                "topK": top_k,
                "maxOutputTokens": max_output_tokens,
            },
            "tools": [{"googleSearch": {}}],
        }
        if response_mime_type:
            payload["generationConfig"]["responseMimeType"] = response_mime_type

        response = session.post(endpoint, json=payload, timeout=120)
        try:
            response.raise_for_status()
        except HTTPError as exc:
            detail = response.text[:2000] if response.text else str(exc)
            raise RuntimeError(f"Vertex Gemini grounded search failed: {detail}") from exc
        body = response.json()
        text = self._extract_rest_text(body)
        sources = self._extract_rest_grounding_sources(body)
        self._log_ai_io(stage="grounded_search", prompt=prompt, response_text=text)
        return text, sources

    @staticmethod
    def _extract_rest_text(body: dict) -> str:
        parts: list[str] = []
        for candidate in body.get("candidates") or []:
            content = candidate.get("content") or {}
            for part in content.get("parts") or []:
                text = str(part.get("text") or "")
                if text:
                    parts.append(text)
        return "\n".join(parts).strip()

    @staticmethod
    def _extract_rest_grounding_sources(body: dict) -> list[dict[str, str]]:
        sources: list[dict[str, str]] = []
        candidates = body.get("candidates") or []
        for candidate in candidates:
            metadata = candidate.get("groundingMetadata") or {}
            chunks = metadata.get("groundingChunks") or []
            if not chunks:
                continue
            for chunk in chunks:
                web = chunk.get("web") or {}
                uri = str(web.get("uri") or "").strip()
                title = str(web.get("title") or "").strip()
                if uri:
                    sources.append({"url": uri, "title": title})

        deduped: list[dict[str, str]] = []
        seen: set[str] = set()
        for source in sources:
            if source["url"] in seen:
                continue
            seen.add(source["url"])
            deduped.append(source)
        return deduped
