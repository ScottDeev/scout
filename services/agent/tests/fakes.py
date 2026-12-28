"""A scripted chat model: replays prepared replies, so agent tests run without any provider."""
from collections.abc import Sequence
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult


class ScriptedChatModel(BaseChatModel):
    replies: list[AIMessage]
    model: str = "scripted"                             # the name callbacks see (ls_model_name)
    calls: list[list[BaseMessage]] = []

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> "ScriptedChatModel":
        return self                                    # the script already knows which tools to call

    def _generate(self, messages: list[BaseMessage], stop=None, run_manager=None, **kwargs) -> ChatResult:
        self.calls.append(list(messages))
        if not self.replies:
            raise AssertionError("the script ran out of replies")
        return ChatResult(generations=[ChatGeneration(message=self.replies.pop(0))])


class RoutedChatModel(BaseChatModel):
    """For parallel agents: each question id has its own script, picked from the task message.

    Branches run concurrently, so one shared script would be consumed in an unpredictable order.
    """
    scripts: dict[str, list[AIMessage]]
    model: str = "routed"
    calls: list[str] = []
    fail: dict[str, str] = {}                           # question id -> error message to raise
    fail_times: int | None = None                       # fail only this many times per question (None: always)

    @property
    def _llm_type(self) -> str:
        return "routed"

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> "RoutedChatModel":
        return self

    def _generate(self, messages: list[BaseMessage], stop=None, run_manager=None, **kwargs) -> ChatResult:
        task = next(str(m.content) for m in messages if m.type == "human")   # also found in a forced answer
        question_id = task.split("Research question ", 1)[1].split(":", 1)[0]
        self.calls.append(question_id)
        if question_id in self.fail and (self.fail_times is None or self.calls.count(question_id) <= self.fail_times):
            raise RuntimeError(self.fail[question_id])
        script = self.scripts[question_id]
        if not script:
            raise AssertionError(f"the script for {question_id} ran out of replies")
        return ChatResult(generations=[ChatGeneration(message=script.pop(0))])
