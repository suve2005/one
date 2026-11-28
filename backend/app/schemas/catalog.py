"""Schemas for read-only agent and skill discovery."""

from typing import Any

from pydantic import BaseModel


class CatalogSection(BaseModel):
    heading: str
    content: str


class CatalogItem(BaseModel):
    id: str
    name: str
    description: str | None = None
    source_path: str
    domain_id: str | None = None
    domain_name: str | None = None
    frontmatter: dict[str, Any] = {}


class CatalogItemDetail(CatalogItem):
    content: str
    sections: list[CatalogSection] = []


class CatalogListResponse(BaseModel):
    items: list[CatalogItem]
    total: int
    toolkit_commit: str
    catalog_revision: str


class SkillDomain(BaseModel):
    id: str
    name: str
    skill_count: int


class SkillDomainResponse(BaseModel):
    domains: list[SkillDomain]
    toolkit_commit: str
    catalog_revision: str


class CatalogDiagnostic(BaseModel):
    item_type: str
    item_id: str | None = None
    source_path: str
    message: str


class CatalogDiagnosticsResponse(BaseModel):
    diagnostics: list[CatalogDiagnostic]
    toolkit_commit: str
    catalog_revision: str