"""Quarantined grader, process 2.3 (C18, C19).

One single-turn call per attempt: the system prompt plus one user message, a fresh
context every time, and never any tools (GuardedClient also refuses tools for this role).
The worst a fooled grader can do is return a wrong value inside the fixed format, which
the validator (2.4) then checks.
"""

from backend.agents.common.context import AgentContext
from backend.agents.grading import config
from backend.agents.grading.assembler import GraderPrompt
from backend.llm.types import Completion


def run(client, prompt: GraderPrompt, ctx: AgentContext) -> Completion:
    return client.complete(
        role="grader",
        system=prompt.system,
        messages=[dict(m) for m in prompt.messages],  # nothing carries over between calls
        tools=None,
        response_schema=prompt.response_schema,
        max_output_tokens=config.GRADER_MAX_OUTPUT_TOKENS,
        ctx=ctx.call_context(prompt.prompt_version),
    )
