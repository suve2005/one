"""Pydantic schemas for Initial Request Understanding (O0.3)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal, Union
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StrictStr,
    field_validator,
    model_validator,
)

ContextType = Literal[
    "initial_idea",
    "discovery_conversation",
    "project_brief",
    "agreed_specification",
    "component_request",
]

SuppliedContextKind = Literal[
    "work_request",
    "conversation_history",
    "project_brief",
    "project_specification",
    "additional_context",
]

MAX_TOTAL_CONTEXT_CHARS = 100_000


def _strip_non_blank_str(value: str) -> str:
    """Trim surrounding whitespace and reject blank strings."""
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("Value must not be empty or blank")
    return cleaned


NonBlankStrictStr = Annotated[StrictStr, AfterValidator(_strip_non_blank_str)]


def _validate_untrusted_text(value: str, *, field_name: str) -> str:
    """Reject null bytes, trim whitespace, and reject blank input text."""
    if "\x00" in value:
        raise ValueError(f"{field_name} must not contain null bytes")
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_name} must not be empty or blank")
    return cleaned


class ConversationTurn(BaseModel):
    """A single turn in a discovery conversation supplied by the caller."""

    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"] = Field(
        ...,
        description="Speaker role for this conversation turn.",
    )
    content: str = Field(
        ...,
        min_length=1,
        max_length=8_000,
        description="Text content of the conversation turn.",
    )

    @field_validator("content")
    @classmethod
    def validate_content(cls, value: str) -> str:
        return _validate_untrusted_text(value, field_name="content")


class UnderstandingInput(BaseModel):
    """Input schema for Initial Request Understanding (O0.3)."""

    model_config = ConfigDict(extra="forbid")

    model_configuration_id: UUID | None = Field(
        default=None,
        description=(
            "Optional explicit model configuration ID. "
            "When omitted, resolves via the work request's engine profile."
        ),
    )
    context_type: ContextType = Field(
        default="initial_idea",
        description="Classification of the request context being analyzed.",
    )
    conversation_history: list[ConversationTurn] | None = Field(
        default=None,
        max_length=100,
        description="Optional caller-supplied discovery conversation turns.",
    )
    project_brief: str | None = Field(
        default=None,
        max_length=32_000,
        description="Optional caller-supplied project brief text.",
    )
    project_specification: str | None = Field(
        default=None,
        max_length=64_000,
        description="Optional caller-supplied agreed project specification text.",
    )
    additional_context: str | None = Field(
        default=None,
        max_length=16_000,
        description="Optional supplementary context supplied by the caller.",
    )

    @field_validator("project_brief", "project_specification", "additional_context")
    @classmethod
    def validate_optional_text_fields(
        cls,
        value: str | None,
        info,
    ) -> str | None:
        if value is None:
            return None
        return _validate_untrusted_text(value, field_name=info.field_name)

    @model_validator(mode="after")
    def validate_context_requirements_and_budget(self) -> UnderstandingInput:
        if self.context_type == "discovery_conversation" and not self.conversation_history:
            raise ValueError(
                "conversation_history is required and must be non-empty when "
                "context_type is 'discovery_conversation'"
            )
        if self.context_type == "project_brief" and not self.project_brief:
            raise ValueError(
                "project_brief is required when context_type is 'project_brief'"
            )
        if (
            self.context_type == "agreed_specification"
            and not self.project_specification
        ):
            raise ValueError(
                "project_specification is required when context_type is "
                "'agreed_specification'"
            )

        total_chars = 0
        if self.conversation_history:
            total_chars += sum(len(turn.content) for turn in self.conversation_history)
        if self.project_brief is not None:
            total_chars += len(self.project_brief)
        if self.project_specification is not None:
            total_chars += len(self.project_specification)
        if self.additional_context is not None:
            total_chars += len(self.additional_context)

        if total_chars > MAX_TOTAL_CONTEXT_CHARS:
            raise ValueError(
                f"Aggregate context length ({total_chars} characters) exceeds "
                f"maximum allowed limit of {MAX_TOTAL_CONTEXT_CHARS} characters"
            )

        return self


class DiscoveryConversationDetails(BaseModel):
    """Context-specific understanding details for discovery conversations."""

    model_config = ConfigDict(extra="forbid")

    detail_type: Literal["discovery_conversation"]
    settled_decisions: list[NonBlankStrictStr]
    open_questions: list[NonBlankStrictStr]
    unresolved_contradictions: list[NonBlankStrictStr]


class ProjectBriefDetails(BaseModel):
    """Context-specific understanding details for project briefs."""

    model_config = ConfigDict(extra="forbid")

    detail_type: Literal["project_brief"]
    in_scope_items: list[NonBlankStrictStr]
    out_of_scope_items: list[NonBlankStrictStr]
    key_deliverables: list[NonBlankStrictStr]


class AgreedSpecificationDetails(BaseModel):
    """Context-specific understanding details for agreed specifications."""

    model_config = ConfigDict(extra="forbid")

    detail_type: Literal["agreed_specification"]
    confirmed_requirements: list[NonBlankStrictStr]
    subsystems_or_components: list[NonBlankStrictStr]
    interface_or_integration_constraints: list[NonBlankStrictStr]
    spec_gaps_or_conflicts: list[NonBlankStrictStr]


class ComponentRequestDetails(BaseModel):
    """Context-specific understanding details for component requests."""

    model_config = ConfigDict(extra="forbid")

    detail_type: Literal["component_request"]
    target_component: NonBlankStrictStr
    applicable_project_requirements: list[NonBlankStrictStr]
    related_components_and_interfaces: list[NonBlankStrictStr]
    deferred_components: list[NonBlankStrictStr]
    conflicts_with_project_context: list[NonBlankStrictStr]


ContextDetails = Annotated[
    Union[
        DiscoveryConversationDetails,
        ProjectBriefDetails,
        AgreedSpecificationDetails,
        ComponentRequestDetails,
    ],
    Field(discriminator="detail_type"),
]


class StructuredUnderstanding(BaseModel):
    """Structured understanding produced for a work request."""

    model_config = ConfigDict(extra="forbid")

    objective: NonBlankStrictStr
    domain: NonBlankStrictStr
    desired_outcome: NonBlankStrictStr
    main_capabilities: list[NonBlankStrictStr]
    constraints: list[NonBlankStrictStr]
    ambiguities: list[NonBlankStrictStr]
    missing_information: list[NonBlankStrictStr]
    assumptions_to_validate: list[NonBlankStrictStr]
    context_details: ContextDetails | None = None


class UnderstandingOut(BaseModel):
    """API response schema for Initial Request Understanding (O0.3)."""

    model_config = ConfigDict(from_attributes=True)

    request_id: UUID = Field(
        description="The originating work request ID.",
    )
    context_type: ContextType = Field(
        description="The request context type analyzed.",
    )
    supplied_context_kinds: list[SuppliedContextKind] = Field(
        description="Ordered list of context sources supplied for this analysis.",
    )
    understanding: StructuredUnderstanding = Field(
        description="Validated structured understanding output.",
    )
    model_config_id: UUID = Field(
        description="The model configuration used for this invocation.",
    )
    provider_id: str = Field(
        description="The AI provider identity.",
    )
    model_id: str = Field(
        description="The selected model identity.",
    )
    invocation_id: UUID = Field(
        description="Unique identifier for the underlying model invocation.",
    )
    input_token_count: int | None = Field(
        default=None,
        description="Number of input tokens, if available.",
    )
    output_token_count: int | None = Field(
        default=None,
        description="Number of output tokens, if available.",
    )
    total_token_count: int | None = Field(
        default=None,
        description="Total token count, if available.",
    )
    execution_duration_ms: int | None = Field(
        default=None,
        description="Execution duration in milliseconds, if available.",
    )
    created_at: datetime = Field(
        description="Understanding response creation timestamp.",
    )
