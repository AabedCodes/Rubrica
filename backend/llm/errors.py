"""Errors raised by the model adapter (C1).

Messages never contain prompt text or personal data: they may end up in logs.
"""


class LLMError(Exception):
    """Base class for adapter errors."""

    reason_code = "llm_error"


class ProgrammingError(LLMError):
    """A caller broke an adapter rule, e.g. passed tools to the grader (C18, C26)."""

    reason_code = "programming_error"


class Paused(LLMError):
    """The course or the whole system is paused (C30)."""

    reason_code = "E_PAUSED"


class BudgetExceeded(LLMError):
    """The per-course budget would be exceeded (C10)."""

    reason_code = "budget_exceeded"


class PersonalDataInPrompt(LLMError):
    """A roster email, display name or user ID appeared in outgoing text (C12, T-22)."""

    reason_code = "personal_data"


class UnknownProvider(LLMError):
    """LLM_PROVIDER names a provider with no adapter yet (real ones arrive in C10)."""

    reason_code = "unknown_provider"


class ScriptError(LLMError):
    """FakeLLM: bad script, or no rule matched a call. Fails loudly on purpose."""

    reason_code = "fake_script"
