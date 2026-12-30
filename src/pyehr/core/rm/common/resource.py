"""RM 1.1.0 common.resource for ADL 1.4, distinct from BASE.resource."""
from __future__ import annotations

from dataclasses import dataclass, field

from pyehr.core.rm.common.generic import RevisionHistory
from pyehr.core.rm.data_types.text import CodePhrase


def _language(code: CodePhrase) -> str:
    if (code.terminology_id.value != "ISO_639-1" or len(code.code_string) != 2
            or not code.code_string.isascii() or not code.code_string.isalpha()
            or not code.code_string.islower()):
        raise ValueError("Expected a language code from ISO_639-1")
    return code.code_string


@dataclass
class TranslationDetails:
    language: CodePhrase
    author: dict[str, str]
    accreditation: str | None = None
    other_details: dict[str, str] | None = None

    def __post_init__(self):
        _language(self.language)


@dataclass
class ResourceDescriptionItem:
    language: CodePhrase
    purpose: str
    keywords: list[str] | None = None
    use: str | None = None
    misuse: str | None = None
    copyright: str | None = None
    original_resource_uri: dict[str, str] | None = None
    other_details: dict[str, str] | None = None

    def __post_init__(self):
        _language(self.language)
        if not self.purpose or "" in (self.use, self.misuse, self.copyright):
            raise ValueError("Description text cannot be empty")


@dataclass
class ResourceDescription:
    original_author: dict[str, str]
    lifecycle_state: str
    details: dict[str, ResourceDescriptionItem]
    other_contributors: list[str] | None = None
    resource_package_uri: str | None = None
    other_details: dict[str, str] | None = None
    parent_resource: AuthoredResource | None = field(default=None, init=False, repr=False, compare=False)

    def __post_init__(self):
        if not self.original_author or not self.lifecycle_state or not self.details:
            raise ValueError("Author, lifecycle state and details are required")
        if any(key != _language(item.language) for key, item in self.details.items()):
            raise ValueError("Description language key mismatch")


@dataclass
class AuthoredResource:
    original_language: CodePhrase
    is_controlled: bool = False
    translations: dict[str, TranslationDetails] | None = None
    description: ResourceDescription | None = None
    revision_history: RevisionHistory | None = None

    def __post_init__(self):
        original = _language(self.original_language)
        if self.is_controlled != (self.revision_history is not None):
            raise ValueError("Only controlled resources require revision history")
        if self.revision_history is not None and not self.revision_history.items:
            raise ValueError("Empty revision history")
        if self.translations == {}:
            raise ValueError("Translations cannot be empty")
        for key, item in (self.translations or {}).items():
            if key == original or key != _language(item.language):
                raise ValueError("Invalid translation key")
        if self.description is not None:
            if self.description.parent_resource is not None:
                raise ValueError("Description already belongs to another resource")
            if set(self.description.details) != set(self.languages_available()):
                raise ValueError("Provide one description per available language")
            self.description.parent_resource = self

    def current_revision(self) -> str:
        if self.revision_history is None:
            return "(uncontrolled)"
        return self.revision_history.most_recent_version()

    def languages_available(self) -> list[str]:
        return [self.original_language.code_string, *(self.translations or {})]
