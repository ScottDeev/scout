"""The question worker: a tool-using agent that researches one question (TECH_SPEC §4.4).

Built with LangChain's create_agent: the model calls web_search and read_page in a loop, then
returns QuestionFindings. Middleware enforces the limits in code, not in the prompt.
"""
from typing import Literal

from langchain.agents import create_agent
from langchain.agents.middleware import ModelCallLimitMiddleware, ToolCallLimitMiddleware, ToolErrorMiddleware
from langchain.agents.structured_output import ProviderStrategy, ToolStrategy
from langchain_core.language_models import BaseChatModel
from langchain_core.tools import BaseTool
from pydantic import BaseModel, Field

from app.graph.prompts import WORKER_SYSTEM_PROMPT

Strategy = Literal["provider", "tool"]

MAX_MODEL_CALLS = 6           # per question: a few searches, a few reads, one answer
MAX_TOOL_CALLS = 8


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
                         max_model_calls: int = MAX_MODEL_CALLS, max_tool_calls: int = MAX_TOOL_CALLS):
    response_format = (ProviderStrategy(QuestionFindings) if strategy == "provider"
                       else ToolStrategy(QuestionFindings))
    return create_agent(
        model, tools,
        system_prompt=WORKER_SYSTEM_PROMPT,
        response_format=response_format,
        middleware=[
            ModelCallLimitMiddleware(run_limit=max_model_calls, exit_behavior="end"),
            ToolCallLimitMiddleware(run_limit=max_tool_calls),
            ToolErrorMiddleware(on_error=tool_error_message),
        ],
        name="question_worker",
    )
