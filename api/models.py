from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class PythonCall(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["python_call"]
    module: str = Field(min_length=1, max_length=240)
    function: str = Field(min_length=1, max_length=128)
    args: list[object] = Field(default_factory=list, max_length=32)
    kwargs: dict[str, object] = Field(default_factory=dict, max_length=32)
    expected: object


class TestSource(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["test_source"]
    filename: str = Field(min_length=1, max_length=240)
    source: str = Field(min_length=1, max_length=100_000)


class ExistingNode(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["existing_node"]
    node_id: str = Field(min_length=1, max_length=500)


class MappingUpdateProperty(BaseModel):
    """Generate a bounded property test for an explicitly stated mapping update contract."""
    model_config = ConfigDict(extra="forbid")
    kind: Literal["mapping_update_property"]
    module: str = Field(pattern=r"^[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*$", max_length=240)
    function: str = Field(pattern=r"^[A-Za-z_]\w*$", max_length=128)


class SortedListProperty(BaseModel):
    """Generate mathematical sort invariants for a one-argument integer-list function."""
    model_config = ConfigDict(extra="forbid")
    kind: Literal["sorted_list_property"]
    module: str = Field(pattern=r"^[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*$", max_length=240)
    function: str = Field(pattern=r"^[A-Za-z_]\w*$", max_length=128)
    input_parameter: str = Field(pattern=r"^[A-Za-z_]\w*$", max_length=128)
    assert_input_immutable: bool = False


class SchemathesisOperation(BaseModel):
    """Exercise one explicitly selected ASGI operation from its generated OpenAPI schema."""
    model_config = ConfigDict(extra="forbid")
    kind: Literal["schemathesis_operation"]
    app_module: str = Field(pattern=r"^[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*$", max_length=240)
    app_attribute: str = Field(pattern=r"^[A-Za-z_]\w*$", max_length=128)
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE"]
    path: str = Field(pattern=r"^/[A-Za-z0-9_./{}-]*$", max_length=300)

    @model_validator(mode="after")
    def safe_openapi_path(self):
        if ".." in self.path:
            raise ValueError("path must not contain parent traversal")
        return self


Reproduction = Annotated[PythonCall | TestSource | ExistingNode | MappingUpdateProperty |
                         SortedListProperty | SchemathesisOperation, Field(discriminator="kind")]


class JobRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    snapshot_id: str = Field(pattern=r"^snap_[0-9a-f]{32}$")
    mode: Literal["test", "verify", "repair"]
    runner: Literal["python-pytest"] = "python-pytest"
    bug_description: str = Field(default="", max_length=20_000)
    reproduction: Reproduction | None = None
    candidate_patch: str | None = Field(default=None, max_length=100_000)
    allow_remote: bool = False
    proposer: Literal["none", "llm", "gemini", "groq", "mini-agent"] = "none"
    provider: Literal["gemini", "groq"] | None = None

    @model_validator(mode="after")
    def consistent(self):
        if self.mode == "verify" and not self.candidate_patch:
            raise ValueError("verify mode requires candidate_patch")
        if self.mode in {"verify", "repair"} and self.reproduction is None:
            raise ValueError("verify and repair modes require reproduction")
        if self.mode == "repair" and self.proposer == "none":
            raise ValueError("repair mode requires an explicitly selected proposer")
        if self.provider is not None and self.proposer not in {"llm", "none"}:
            raise ValueError("provider must be selected with proposer='llm'")
        if self.provider is not None and self.mode != "repair":
            raise ValueError("provider is only valid in repair mode")
        if self.mode != "repair" and self.proposer != "none":
            raise ValueError("proposer is only valid in repair mode")
        if self.allow_remote and self.mode != "repair":
            raise ValueError("allow_remote is only valid in repair mode")
        return self


class GitHubSnapshotRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    owner: str = Field(min_length=1, max_length=100)
    repo: str = Field(min_length=1, max_length=100)
    ref: str | None = Field(default=None, max_length=200)
    subdirectory: str | None = Field(default=None, max_length=240)


class TestPlanRequest(BaseModel):
    __test__ = False
    model_config = ConfigDict(extra="forbid")
    bug_description: str = Field(min_length=1, max_length=20_000)
    expected_behavior: str | None = Field(default=None, max_length=10_000)
    target_file: str | None = Field(default=None, max_length=240)
    target_symbol: str | None = Field(default=None, max_length=128)
