"""Domain exceptions used by the runtime."""


class AgentError(Exception):
    """Base exception for the project."""


class ConfigurationError(AgentError):
    """Raised when runtime configuration is incomplete."""


class DecisionParseError(AgentError):
    """Raised when an LLM response cannot be parsed into a decision."""


class SchemaValidationError(AgentError):
    """Raised when tool arguments do not satisfy the declared schema."""


class ToolRegistrationError(AgentError):
    """Raised when a tool cannot be registered."""


class ToolNotFoundError(AgentError):
    """Raised when the model requests an unknown tool."""


class ToolExecutionError(AgentError):
    """Raised when a tool fails during execution."""

