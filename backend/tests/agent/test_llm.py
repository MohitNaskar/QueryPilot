"""The Gemini cascade: its order, its configuration and its fallback behaviour. No network needed."""

from __future__ import annotations

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableWithFallbacks

from ai.llm import FREE_MODEL_NAMES, build_llm

EXPECTED = [
    "gemini-3.8-flash", "gemini-3.7-flash", "gemini-3.6-flash", "gemini-3.5-flash", "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite", "gemini-3-flash-preview", "gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.5-pro",
]  # fmt: skip


def test_the_model_list_and_its_order_are_fixed() -> None:
    assert FREE_MODEL_NAMES == EXPECTED


@pytest.mark.parametrize("key", ["", None])
def test_an_empty_api_key_is_refused_at_build_time(key) -> None:
    with pytest.raises(RuntimeError, match="GOOGLE_API_KEY is not set."):
        build_llm(key)  # type: ignore[arg-type]


def test_the_cascade_has_every_model_in_order_with_no_retries() -> None:
    llm = build_llm("not-a-real-key")
    assert isinstance(llm, RunnableWithFallbacks)
    models = [llm.runnable, *llm.fallbacks]
    assert [m.model.removeprefix("models/") for m in models] == EXPECTED
    assert all(m.max_retries == 0 for m in models)  # a failing model is skipped, never retried
    assert all(m.timeout == 30 for m in models)
    assert llm.exceptions_to_handle == (Exception,)


def test_the_api_key_is_not_exposed_in_the_repr() -> None:
    assert "not-a-real-key" not in repr(build_llm("not-a-real-key"))


def test_a_failing_model_falls_through_to_the_next() -> None:
    """The same with_fallbacks mechanism, with fake models: the first two fail, the third answers."""

    class Failing(GenericFakeChatModel):
        def _generate(self, *args, **kwargs):
            raise RuntimeError("429 quota exhausted")

    good = GenericFakeChatModel(messages=iter([AIMessage(content="answer from the third model")]))
    cascade = Failing(messages=iter([])).with_fallbacks([Failing(messages=iter([])), good], exceptions_to_handle=(Exception,))
    assert cascade.invoke("hello").content == "answer from the third model"
