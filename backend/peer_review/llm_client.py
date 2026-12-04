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
    """Thin Groq wrapper for structured JSON generation with retries and usage tracking."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        timeout: float = 60.0,
    ):
        resolved_key = api_key if api_key is not None else settings.groq_api_key
        if not resolved_key or resolved_key == "your_groq_api_key_here":
            raise ValueError("Brak GROQ_API_KEY w backend/.env")

        from groq import Groq

        self.model = model or settings.groq_model
        self.timeout = timeout
        self.client = Groq(api_key=resolved_key, timeout=timeout)

    def generate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        schema: type[T],
        max_retries: int = 2,
        temperature: float = 0.4,
        max_tokens: int = 1200,
    ) -> tuple[T, LLMUsage]:
        """Generate and validate a Pydantic model from Groq chat completions."""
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
                response = self.client.chat.completions.create(
                    model=self.model,
                    messages=messages,
                    temperature=temperature,
                    max_tokens=max_tokens,
                )
            except Exception as exc:
                elapsed_ms = round((time.perf_counter() - start_time) * 1000, 2)
                raise LLMClientError(
                    f"Groq API error after {elapsed_ms} ms: {exc}"
                ) from exc

            usage_obj = getattr(response, "usage", None)
            if usage_obj is not None:
                total_prompt_tokens += int(getattr(usage_obj, "prompt_tokens", 0) or 0)
                total_completion_tokens += int(getattr(usage_obj, "completion_tokens", 0) or 0)
                total_tokens += int(getattr(usage_obj, "total_tokens", 0) or 0)

            raw = response.choices[0].message.content if response.choices else None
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
