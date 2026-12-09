import json
import time
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from config import settings
from peer_review.models import LLMUsage


T = TypeVar("T", bound=BaseModel)


class LLMClientError(RuntimeError):
    """Raised when structured LLM generation fails after retries or configuration is invalid."""


def sum_llm_usage(usages: list[LLMUsage], model: str = "") -> LLMUsage:
    """Aggregate multiple LLMUsage records into a single summary."""
    resolved_model = model or next((u.model for u in usages if u.model), "")
    prompt_tokens = sum(u.prompt_tokens for u in usages)
    completion_tokens = sum(u.completion_tokens for u in usages)
    total_tokens = sum(u.total_tokens for u in usages) or (prompt_tokens + completion_tokens)
    return LLMUsage(
        model=resolved_model,
        calls=sum(u.calls for u in usages),
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total_tokens,
        duration_ms=round(sum(u.duration_ms for u in usages), 2),
    )


def _strip_code_fences(raw: str) -> str:
    clean = raw.strip()
    if clean.startswith("```"):
        lines = clean.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        clean = "\n".join(lines).strip()
    return clean


class LLMClient:
    """Thin Groq / Ollama wrapper for structured JSON generation with retries and usage tracking."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        timeout: float = 60.0,
        provider: str | None = None,
        base_url: str | None = None,
    ):
        self.provider = (provider or settings.llm_provider or "groq").strip().lower()
        self.timeout = timeout
        self.client = None
        self.base_url = (base_url or settings.ollama_base_url or "http://localhost:11434").rstrip("/")
        if self.base_url.endswith("/v1"):
            self.base_url = self.base_url[:-3].rstrip("/")

        if self.provider == "ollama":
            self.model = model or settings.ollama_model or "qwen2.5:3b"
        elif self.provider == "groq":
            resolved_key = api_key if api_key is not None else settings.groq_api_key
            if not resolved_key or resolved_key == "your_groq_api_key_here":
                raise ValueError("Brak GROQ_API_KEY w backend/.env")

            from groq import Groq

            self.model = model or settings.groq_model
            self.client = Groq(api_key=resolved_key, timeout=timeout)
        else:
            raise ValueError(f"Unsupported llm_provider: {self.provider!r} (expected 'groq' or 'ollama')")

    def _chat_completion(
        self,
        messages: list[dict[str, str]],
        temperature: float,
        max_tokens: int,
    ) -> tuple[str | None, int, int, int]:
        """Return (raw_content, prompt_tokens, completion_tokens, total_tokens)."""
        if self.provider == "ollama":
            import httpx

            resp = httpx.post(
                f"{self.base_url}/api/chat",
                json={
                    "model": self.model,
                    "messages": messages,
                    "stream": False,
                    "format": "json",
                    "options": {
                        "temperature": temperature,
                        "num_predict": max_tokens,
                    },
                },
                timeout=self.timeout,
            )
            resp.raise_for_status()
            data = resp.json()
            raw = (data.get("message") or {}).get("content")
            p_tok = int(data.get("prompt_eval_count") or 0)
            c_tok = int(data.get("eval_count") or 0)
            return raw, p_tok, c_tok, p_tok + c_tok

        assert self.client is not None
        response = self.client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        usage_obj = getattr(response, "usage", None)
        p_tok = int(getattr(usage_obj, "prompt_tokens", 0) or 0) if usage_obj else 0
        c_tok = int(getattr(usage_obj, "completion_tokens", 0) or 0) if usage_obj else 0
        t_tok = int(getattr(usage_obj, "total_tokens", 0) or 0) if usage_obj else (p_tok + c_tok)
        raw = response.choices[0].message.content if response.choices else None
        return raw, p_tok, c_tok, t_tok

    def generate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        schema: type[T],
        max_retries: int = 2,
        temperature: float = 0.4,
        max_tokens: int = 1200,
    ) -> tuple[T, LLMUsage]:
        """Generate and validate a Pydantic model from Groq or Ollama chat completions."""
        messages: list[dict[str, str]] = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

        total_calls = 0
        total_prompt_tokens = 0
        total_completion_tokens = 0
        total_tokens = 0
        start_time = time.perf_counter()
        last_error: Exception | None = None

        for attempt in range(max_retries + 1):
            total_calls += 1
            try:
                raw, p_tok, c_tok, t_tok = self._chat_completion(
                    messages=messages,
                    temperature=temperature,
                    max_tokens=max_tokens,
                )
            except Exception as exc:
                elapsed_ms = round((time.perf_counter() - start_time) * 1000, 2)
                provider_label = "Ollama" if self.provider == "ollama" else "Groq"
                raise LLMClientError(
                    f"{provider_label} API error after {elapsed_ms} ms: {exc}"
                ) from exc

            total_prompt_tokens += p_tok
            total_completion_tokens += c_tok
            total_tokens += t_tok

            if not raw or not raw.strip():
                last_error = ValueError("Model returned an empty response")
                if attempt < max_retries:
                    messages.append({"role": "assistant", "content": ""})
                    messages.append({
                        "role": "user",
                        "content": "Your previous response was empty. Return ONLY a valid JSON object matching the requested schema.",
                    })
                continue

            clean = _strip_code_fences(raw)
            try:
                parsed = json.loads(clean)
                if not isinstance(parsed, dict):
                    raise ValueError("JSON root must be an object")
                validated = schema.model_validate(parsed)
                elapsed_ms = round((time.perf_counter() - start_time) * 1000, 2)
                return validated, LLMUsage(
                    model=self.model,
                    calls=total_calls,
                    prompt_tokens=total_prompt_tokens,
                    completion_tokens=total_completion_tokens,
                    total_tokens=total_tokens,
                    duration_ms=elapsed_ms,
                )
            except (json.JSONDecodeError, ValidationError, ValueError) as exc:
                last_error = exc
                if attempt < max_retries:
                    messages.append({"role": "assistant", "content": raw})
                    messages.append({
                        "role": "user",
                        "content": (
                            f"Your previous JSON was invalid ({exc}). "
                            "Fix it and return ONLY a valid JSON object without Markdown fences."
                        ),
                    })

        elapsed_ms = round((time.perf_counter() - start_time) * 1000, 2)
        raise LLMClientError(
            f"Failed to generate valid {schema.__name__} after {max_retries + 1} attempts "
            f"({elapsed_ms} ms): {last_error}"
        ) from last_error


def generate_structured(
    system_prompt: str,
    user_prompt: str,
    schema: type[T],
    max_retries: int = 2,
    temperature: float = 0.4,
    max_tokens: int = 1200,
) -> tuple[T, LLMUsage]:
    """Convenience function creating a default LLMClient and calling generate_structured."""
    return LLMClient().generate_structured(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        schema=schema,
        max_retries=max_retries,
        temperature=temperature,
        max_tokens=max_tokens,
    )
