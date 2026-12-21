"""TestNinja's own model calls go to OpenRouter first. When OpenRouter refuses them for credits
(or refuses the key), they move to Gemini on Vertex AI, paid from the GCP project, with no one
changing a setting: Gemini Helium, else Gemini 3.8 Flash, else Gemini 4 Hydrogen. Vertex refuses
Google's newest models now and then to some billing countries (India among them) and is short of
capacity at times, so the model that last answered is tried first. The move holds for an hour,
then OpenRouter is tried again, so topping up its credits brings it back.

The team's own model (settings → AI model) never moves: the team chose where its data goes.
The backend has a copy of this file (testninja_backend/fallback.py); keep the two the same.
"""

from __future__ import annotations

import logging
import os
import re
import time

log = logging.getLogger("testninja.fallback")

RETRY_AFTER_S = 3600
# The Gemini API wants a thought signature on the model's function calls; calls made by another
# model have none, and this value tells it to skip the check (Google's documented escape).
SKIP_SIGNATURE = b"skip_thought_signature_validator"

_moved_at: float | None = None
_answered: str | None = None  # the backup model that answered last
_SPENT = re.compile(r"credit|afford|insufficient|payment|billing|quota|flagged", re.IGNORECASE)


def backup_models() -> list[str]:
    """The Gemini models on Vertex AI to move to, tried in order: TESTNINJA_BACKUP_MODELS, comma
    separated; "" turns the move off."""
    given = os.environ.get("TESTNINJA_BACKUP_MODELS",
                           "gemini-helium,gemini-3.8-flash,gemini-4-hydrogen")
    names = [m.strip() for m in given.split(",") if m.strip()]
    if _answered in names:
        names.remove(_answered)
        names.insert(0, _answered)
    return names


def answered(name: str) -> None:
    global _answered
    _answered = name


def backup_model() -> str:
    """The first backup model ("" when the move is off), for prices."""
    return next(iter(backup_models()), "")


def on_backup() -> bool:
    """Whether calls go to the backup now."""
    global _moved_at
    if _moved_at is not None and time.monotonic() - _moved_at > RETRY_AFTER_S:
        _moved_at = None
        log.info("trying OpenRouter again")
    return _moved_at is not None and bool(backup_models())


def openrouter_spent(err: BaseException) -> bool:
    """Whether OpenRouter refused the call for credits or for its key, not for the request."""
    if getattr(err, "status_code", None) in (401, 402, 403):
        return True
    return bool(_SPENT.search(str(err)))


def move(err: BaseException) -> bool:
    """Move to the backup after OpenRouter refused; False when the move is off."""
    global _moved_at
    if not backup_models():
        return False
    if _moved_at is None:
        log.warning("OpenRouter refused (%s); using %s on Vertex AI", str(err)[:300],
                    " or ".join(backup_models()))
    _moved_at = time.monotonic()
    return True


def vertex_project() -> str | None:
    project = os.environ.get("GOOGLE_CLOUD_PROJECT")
    if not project:
        import google.auth
        project = google.auth.default()[1]
    return project


def backup_args(name: str) -> dict:
    """LiteLLM options for a backup model. Gemini's newest models answer only on the global
    endpoint."""
    return {"model": f"vertex_ai/{name}", "vertex_project": vertex_project(),
            "vertex_location": "global"}


async def backup_completion(litellm, **kwargs):
    names = backup_models()
    for i, name in enumerate(names):
        try:
            res = await litellm.acompletion(**backup_args(name), **kwargs)
            answered(name)
            return res
        except Exception as err:
            if i == len(names) - 1:
                raise
            log.warning("%s refused (%s); trying the next backup", name, str(err)[:200])


async def acompletion(litellm, model: str, extra: dict, **kwargs):
    """litellm.acompletion for `model` with `extra` options, moved to the backup when `model` is
    on OpenRouter and OpenRouter is out of credits."""
    on_openrouter = model.startswith("openrouter/")
    if on_openrouter and on_backup():
        return await backup_completion(litellm, **kwargs)
    try:
        return await litellm.acompletion(model=model, **extra, **kwargs)
    except Exception as err:
        if on_openrouter and openrouter_spent(err) and move(err):
            return await backup_completion(litellm, **kwargs)
        raise


_CLASS = None


def fallback_llm(primary):
    """An ADK model that is `primary` (OpenRouter through LiteLLM) until OpenRouter is out of
    credits, then the backup Gemini models on Vertex AI, mid-run included."""
    global _CLASS
    if _CLASS is None:
        from google.adk.models.base_llm import BaseLlm
        from pydantic import Field

        class FallbackLlm(BaseLlm):
            primary: BaseLlm
            backups: dict = Field(default_factory=dict)

            def backup_llm(self, name: str) -> BaseLlm:
                if name not in self.backups:
                    from google.adk.models.google_llm import Gemini
                    self.backups[name] = Gemini(model=name, client_kwargs={
                        "vertexai": True, "project": vertex_project(), "location": "global"})
                return self.backups[name]

            async def generate_content_async(self, llm_request, stream: bool = False):
                if not on_backup():
                    llm_request.model = self.primary.model
                    got = False
                    try:
                        async for response in self.primary.generate_content_async(llm_request,
                                                                                  stream):
                            got = True
                            yield response
                        return
                    except Exception as err:
                        if got or not openrouter_spent(err) or not move(err):
                            raise
                for content in llm_request.contents or []:
                    for part in content.parts or []:
                        if part.function_call and not part.thought_signature:
                            part.thought_signature = SKIP_SIGNATURE
                names = backup_models()
                for i, name in enumerate(names):
                    llm_request.model = name
                    answered_now = False
                    try:
                        async for response in self.backup_llm(name).generate_content_async(
                                llm_request, stream):
                            if not answered_now:
                                answered(name)
                            answered_now = True
                            yield response
                        return
                    except Exception as err:
                        if answered_now or i == len(names) - 1:
                            raise
                        log.warning("%s refused (%s); trying the next backup", name,
                                    str(err)[:200])

        _CLASS = FallbackLlm
    return _CLASS(model=primary.model, primary=primary)
