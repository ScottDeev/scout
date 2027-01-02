"""The question worker: a tool-using agent that researches one question (TECH_SPEC §4.4).

Built with LangChain's create_agent: the model calls web_search and read_page in a loop, then
returns QuestionFindings. Middleware enforces the limits in code, not in the prompt.
"""
from typing import Literal

from langchain.agents import create_agent
from langchain.agents.middleware import (
    ModelCallLimitMiddleware,
    ModelRetryMiddleware,
    ToolCallLimitMiddleware,
    ToolErrorMiddleware,
)
from langchain.agents.structured_output import ProviderStrategy, ToolStrategy
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import BaseTool
from pydantic import BaseModel, Field

from app.graph.prompts import ANSWER_NOW, WORKER_SYSTEM_PROMPT
from app.llm.errors import is_transient
from app.llm.fallback import Breakers, FallbackMiddleware

Strategy = Literal["provider", "tool"]

MAX_MODEL_CALLS = 6           # per question: a few searches, a few reads, one answer
MAX_TOOL_CALLS = 8
RETRIES = 3                   # on overload (503, timeouts) only; a rate limit is never retried
RETRY_DELAY = 10.0            # seconds before the first retry, then x3 (10, 30, 90)
NOTES_CHARS = 16_000          # how much of the agent's tool results the forced answer sees


class EvidenceItem(BaseModel):
    claim: str = Field(description="One sentence, in your own words")
    source_url: str = Field(description="The URL of a page you read")
    quote: str = Field(description="A passage copied exactly from that page, under 300 characters")


class QuestionFindings(BaseModel):
    findings: list[EvidenceItem]
    gaps: list[str] = Field(description="What you could not find, or where sources disagree")


def tool_error_message(error: Exception, request) -> str:
    """A failing tool becomes a message the model can react to, instead of crashing the run."""
    return f"The tool failed ({type(error).__name__}). Try a different query or another page."


def build_question_agent(model: BaseChatModel, tools: list[BaseTool], strategy: Strategy = "tool",
                         max_model_calls: int = MAX_MODEL_CALLS, max_tool_calls: int = MAX_TOOL_CALLS,
                         retry_delay: float = RETRY_DELAY, fallback: BaseChatModel | None = None,
                         breakers: Breakers | None = None):
    """`fallback` takes over calls the primary can't serve; `breakers` (shared by the run) remembers an
    outage so later calls skip straight to the fallback (app/llm/fallback.py)."""
    response_format = (ProviderStrategy(QuestionFindings) if strategy == "provider"
                       else ToolStrategy(QuestionFindings))
    return create_agent(
        model, tools,
        system_prompt=WORKER_SYSTEM_PROMPT,
        response_format=response_format,
        middleware=[
            ModelCallLimitMiddleware(run_limit=max_model_calls, exit_behavior="end"),
            *([FallbackMiddleware(fallback, breakers or Breakers())] if fallback is not None else []),
            ModelRetryMiddleware(max_retries=RETRIES, retry_on=is_transient, on_failure="error",
                                 initial_delay=retry_delay, backoff_factor=3.0, max_delay=90.0),
            ToolCallLimitMiddleware(run_limit=max_tool_calls),
            ToolErrorMiddleware(on_error=tool_error_message),
        ],
        name="question_worker",
        # No checkpoints of its own. Called inside the research node, it would otherwise inherit the run's
        # checkpointer and save every step: page text (storage on a 0.5 GB free database) and, when a call
        # fails, the exception text, which is where a provider echoing a key would leak it (TECH_SPEC §11.3).
        # The research node is the unit of resume anyway.
        checkpointer=False,
    )


def answer_now_messages(task: str, messages: list[BaseMessage]) -> list[BaseMessage]:
    """For an agent stopped by its call limit before answering: everything its tools returned, as plain
    text, plus "answer now". Plain text works with any provider; replaying a transcript that ends in an
    unanswered tool call does not."""
    notes = "\n\n".join(str(m.content) for m in messages if isinstance(m, ToolMessage))[-NOTES_CHARS:]
    return [SystemMessage(WORKER_SYSTEM_PROMPT),
            HumanMessage(f"{task}\n\nWhat your searches and page reads returned:\n{notes}\n\n{ANSWER_NOW}")]


async def answer_now(model: BaseChatModel, task: str, messages: list[BaseMessage],
                     config: dict | None = None) -> QuestionFindings | None:
    """One extra call that must return the structured answer. Quotes are still checked by code."""
    structured = model.with_structured_output(QuestionFindings)
    result = await structured.ainvoke(answer_now_messages(task, messages), config=config)
    return result if isinstance(result, QuestionFindings) else None
