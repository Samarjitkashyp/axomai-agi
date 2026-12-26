import os
import time
from typing import Optional, List, Dict, Any
from dotenv import load_dotenv
from openai import OpenAI
from axomai.config import settings

load_dotenv()

class LLMBrain:
    """
    Central LLM Client for AxomAI Agents.
    Supports OpenAI and Google Gemini with automatic failover, retries, timeouts, and usage telemetry.
    """
    def __init__(self, model_name: str = "gpt-4o"):
        self.model_name = model_name
        self.openai_key = os.getenv("OPENAI_API_KEY")
        self.gemini_key = os.getenv("GEMINI_API_KEY")
        self.openai_client: Optional[OpenAI] = None
        self.gemini_client = None
        self.last_error: Optional[str] = None
        self.usage_stats: Dict[str, int] = {
            "requests": 0,
            "failovers": 0,
            "errors": 0,
            "estimated_tokens": 0,
        }

        if self.openai_key:
            self.openai_client = OpenAI(api_key=self.openai_key, timeout=30.0)

        if self.gemini_key:
            try:
                from google import genai
                self.gemini_client = genai.Client(api_key=self.gemini_key)
            except Exception:
                self.gemini_client = None

    def set_model(self, model_name: str):
        """Dynamically switch model provider"""
        self.model_name = model_name

    @property
    def is_available(self) -> bool:
        return self.gemini_client is not None or self.openai_client is not None

    def _call_provider(
        self,
        model: str,
        system_prompt: str,
        user_prompt: str,
        temperature: float,
        max_tokens: int,
    ) -> str:
        if model.startswith("gemini"):
            if not self.gemini_client:
                raise RuntimeError("GEMINI_API_KEY not configured or google-genai client unavailable")
            full_prompt = f"{system_prompt}\n\n{user_prompt}"
            response = self.gemini_client.models.generate_content(model=model, contents=full_prompt)
            return response.text or ""

        if not self.openai_client:
            raise RuntimeError("OPENAI_API_KEY not configured")
        response = self.openai_client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=temperature,
            max_tokens=max_tokens,
            timeout=30.0,
        )
        return response.choices[0].message.content or ""

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.2,
        max_tokens: int = 8192,
        model_override: Optional[str] = None
    ) -> str:
        """
        Generate grounded reasoning from LLM with exponential backoff retry and provider failover.
        """
        active_model = model_override or self.model_name
        self.last_error = None
        self.usage_stats["requests"] += 1

        candidates = [active_model]
        if active_model.startswith("gemini") and self.openai_client:
            candidates.append("gpt-4o")
        elif not active_model.startswith("gemini") and self.gemini_client:
            candidates.append("gemini-2.5-flash")

        errors: List[str] = []
        for idx, model in enumerate(candidates):
            if idx > 0:
                self.usage_stats["failovers"] += 1
            for attempt in range(2):
                try:
                    text = self._call_provider(model, system_prompt, user_prompt, temperature, max_tokens)
                    self.usage_stats["estimated_tokens"] += max(1, (len(system_prompt) + len(user_prompt) + len(text)) // 4)
                    return text
                except Exception as exc:
                    errors.append(f"{model}: {exc}")
                    if attempt == 0:
                        time.sleep(0.4)

        self.usage_stats["errors"] += 1
        self.last_error = "; ".join(errors)
        return f"[LLM Inference Error: {self.last_error}]"

    def _stream_provider(
        self,
        model: str,
        system_prompt: str,
        user_prompt: str,
        temperature: float,
        max_tokens: int,
    ):
        if model.startswith("gemini"):
            if not self.gemini_client:
                raise RuntimeError("GEMINI_API_KEY not configured or google-genai client unavailable")
            full_prompt = f"{system_prompt}\n\n{user_prompt}"
            response = self.gemini_client.models.generate_content_stream(model=model, contents=full_prompt)
            for chunk in response:
                if chunk.text:
                    yield chunk.text
            return

        if not self.openai_client:
            raise RuntimeError("OPENAI_API_KEY not configured")
        response = self.openai_client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=temperature,
            max_tokens=max_tokens,
            stream=True,
            timeout=30.0,
        )
        for chunk in response:
            if chunk.choices and chunk.choices[0].delta.content:
                yield chunk.choices[0].delta.content

    def stream_generate(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.2,
        max_tokens: int = 8192,
        model_override: Optional[str] = None
    ):
        """
        Stream grounded reasoning tokens from LLM with automatic provider failover.
        """
        active_model = model_override or self.model_name
        self.last_error = None
        self.usage_stats["requests"] += 1

        candidates = [active_model]
        if active_model.startswith("gemini") and self.openai_client:
            candidates.append("gpt-4o")
        elif not active_model.startswith("gemini") and self.gemini_client:
            candidates.append("gemini-2.5-flash")

        errors: List[str] = []
        for idx, model in enumerate(candidates):
            if idx > 0:
                self.usage_stats["failovers"] += 1
            emitted = False
            try:
                for token in self._stream_provider(model, system_prompt, user_prompt, temperature, max_tokens):
                    emitted = True
                    yield token
                return
            except Exception as exc:
                errors.append(f"{model}: {exc}")
                if emitted:
                    break

        self.usage_stats["errors"] += 1
        self.last_error = "; ".join(errors)
        yield f"[LLM Stream Error: {self.last_error}]"

# Global Singleton instance
llm_brain = LLMBrain()

