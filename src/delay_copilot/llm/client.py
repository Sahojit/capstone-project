"""The only gateway to any model: LiteLLM, wrapped by instructor for structured output."""

import os
import re
import time
from dataclasses import dataclass
from typing import Any, Protocol, TypeVar

import instructor
import litellm
from pydantic import BaseModel
from tenacity import AsyncRetrying, RetryCallState, retry_if_exception_type, stop_after_attempt

from delay_copilot.config import Settings
from delay_copilot.llm.limiter import TokenBucket, TokenWindow

litellm.telemetry = False
litellm.drop_params = True  # e.g. providers without a seed parameter

T = TypeVar("T", bound=BaseModel)


@dataclass(frozen=True)
class LlmResult[T]:
    value: T
    model_id: str
    latency_ms: int
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float | None


class Llm(Protocol):
    async def structured(
        self,
        model: str,
        messages: list[dict[str, str]],
        response_model: type[T],
        context: dict[str, Any] | None = None,
    ) -> LlmResult[T]: ...


def estimate_tokens(messages: list[dict[str, str]]) -> int:
    """Rough request size for pacing: prompt characters / 3.2, plus room for the reply."""
    return round(sum(len(m["content"]) for m in messages) / 3.2) + 1100


def _rate_limit_wait(state: RetryCallState) -> float:
    exc = state.outcome.exception() if state.outcome else None
    response = getattr(exc, "response", None)
    header = response.headers.get("retry-after") if response is not None else None
    try:
        if header:
            wait = float(header)
        else:
            told = re.search(r"try again in (\d+(?:\.\d+)?)(ms|s)", str(exc))
            seconds = (
                float(told.group(1)) / (1000 if told and told.group(2) == "ms" else 1)
                if told
                else 0
            )
            wait = max(seconds + 1, float(5 * state.attempt_number))
    except ValueError:
        return 30.0
    # A long retry-after means a quota (not a burst) was hit: fail fast instead of sleeping.
    return min(wait, 90.0)


class LiteLlm:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.bucket = TokenBucket(settings.groq_rpm_limit)
        self.window = TokenWindow(settings.groq_tpm_limit)
        self.client = instructor.from_litellm(litellm.acompletion, mode=instructor.Mode.JSON)
        self.langfuse: Any = None
        if settings.langfuse_public_key and settings.langfuse_secret_key:
            from langfuse import Langfuse

            self.langfuse = Langfuse(
                public_key=settings.langfuse_public_key,
                secret_key=settings.langfuse_secret_key,
                host=settings.langfuse_host,
            )

    def _provider_kwargs(self, model: str) -> dict[str, Any]:
        provider = model.split("/", 1)[0]
        if provider.startswith("ollama"):
            return {"api_base": self.settings.ollama_base_url, "num_ctx": 8192}
        if provider == "groq":
            return {"api_key": self.settings.groq_api_key or os.getenv("GROQ_API_KEY")}
        return {}

    async def structured(
        self,
        model: str,
        messages: list[dict[str, str]],
        response_model: type[T],
        context: dict[str, Any] | None = None,
    ) -> LlmResult[T]:
        if not model:
            raise RuntimeError("no model configured (LITELLM_CLASSIFY_MODEL / _DRAFT_MODEL)")
        started = time.perf_counter()
        async for attempt in AsyncRetrying(
            stop=stop_after_attempt(8),
            retry=retry_if_exception_type(litellm.RateLimitError),
            wait=_rate_limit_wait,
            reraise=True,
        ):
            with attempt:
                if model.startswith("groq/"):
                    await self.bucket.acquire()
                    await self.window.acquire(estimate_tokens(messages))
                # instructor validates, rejects, and retries with the error fed back.
                try:
                    value, completion = await self.client.chat.completions.create_with_completion(
                        model=model,
                        messages=messages,
                        response_model=response_model,
                        context=context,
                        max_retries=3,
                        temperature=self.settings.llm_temperature,
                        seed=self.settings.llm_seed,
                        **self._provider_kwargs(model),
                    )
                except Exception as exc:
                    # instructor wraps provider errors; surface a rate limit so it is retried.
                    cause = exc.__cause__ or exc
                    if isinstance(cause, litellm.RateLimitError):
                        raise cause from None
                    raise
        latency = round((time.perf_counter() - started) * 1000)
        usage = getattr(completion, "usage", None)
        try:
            cost: float | None = litellm.completion_cost(completion, model=model)
        except Exception:
            cost = None  # model missing from LiteLLM's price table
        result = LlmResult(
            value=value,
            model_id=model,
            latency_ms=latency,
            prompt_tokens=getattr(usage, "prompt_tokens", 0) or 0,
            completion_tokens=getattr(usage, "completion_tokens", 0) or 0,
            cost_usd=cost,
        )
        if self.langfuse:
            with self.langfuse.start_as_current_observation(
                as_type="generation", name=response_model.__name__, model=model, input=messages
            ) as span:
                span.update(
                    output=value.model_dump(mode="json"),
                    metadata={"latency_ms": latency},
                    usage_details={
                        "input": result.prompt_tokens,
                        "output": result.completion_tokens,
                    },
                )
        return result
