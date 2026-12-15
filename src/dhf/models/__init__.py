from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Claim(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str
    kind: Literal["sourced", "inferred", "suggested"]
    citations: list[str]
    confidence: float | None = Field(default=None, ge=0, le=1)

    @model_validator(mode="after")
    def uncertain_confidence(self) -> "Claim":
        if self.kind != "sourced" and self.confidence is None:
            raise ValueError("Confidence required for uncertain claims")
        return self


class Claims(BaseModel):
    model_config = ConfigDict(extra="forbid")
    claims: list[Claim]


class Question(BaseModel):
    """What the model asks instead of guessing; the validator keeps at most three."""

    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1)
    about: list[str]
    why: str
    options: list[str] = Field(default_factory=list)


class ClaimsV2(BaseModel):
    model_config = ConfigDict(extra="forbid")
    claims: list[Claim]
    questions: list[Question] = Field(default_factory=list)


class SupportVerdict(BaseModel):
    model_config = ConfigDict(extra="forbid")
    claim_key: str
    support: Literal["supported", "partial", "unsupported"]
    rationale: Claim


class SupportChecks(BaseModel):
    model_config = ConfigDict(extra="forbid")
    results: list[SupportVerdict]


class Edit(BaseModel):
    """One AI-proposed change to an existing document, quoting the text it applies to."""

    model_config = ConfigDict(extra="forbid")
    action: Literal["replace", "insert_after", "comment"]
    find: str
    text: str
    reason: str
    category: Literal[
        "contradiction",
        "missing_requirement",
        "incomplete",
        "ambiguity",
        "consistency",
        "terminology",
    ]
    severity: Literal["major", "minor"]
    kind: Literal["sourced", "inferred", "suggested"]
    citations: list[str]
    confidence: float | None = Field(default=None, ge=0, le=1)


class Edits(BaseModel):
    model_config = ConfigDict(extra="forbid")
    edits: list[Edit]


def output_model(schema_id: str) -> type[BaseModel]:
    return {
        "claims.v1": Claims,
        "claims.v2": ClaimsV2,
        "support.v1": SupportChecks,
        "edits.v1": Edits,
    }[schema_id]


def strict_claims_schema() -> dict:
    return strict_output_schema("claims.v1")


def strict_output_schema(schema_id: str) -> dict:
    """Strict provider schema; confidence is required but may be null for sourced claims."""
    import json
    from pathlib import Path

    output_model(schema_id)  # Reject unknown/path-traversal schema names.
    schema = json.loads(Path(f"specs/schemas/{schema_id}.json").read_text(encoding="utf-8"))

    def strip_bounds(value: object) -> None:
        if isinstance(value, dict):
            if "properties" in value:
                value["required"] = list(value["properties"])
                for prop in value["properties"].values():
                    prop.pop("default", None)
            for key in ("minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum"):
                value.pop(key, None)
            for child in value.values():
                strip_bounds(child)
        elif isinstance(value, list):
            for child in value:
                strip_bounds(child)

    strip_bounds(schema)
    return schema
