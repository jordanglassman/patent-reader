"""Provider-independent document tree. Text offsets use Unicode code points."""
from dataclasses import asdict, dataclass, field
import json
from typing import Iterator


@dataclass
class Node:
    kind: str
    id: str
    source_path: str
    text: str = ''
    label: str | None = None
    attributes: dict[str, str] = field(default_factory=dict)
    children: list['Node'] = field(default_factory=list)

    def walk(self, kind: str | None = None) -> Iterator['Node']:
        if kind is None or self.kind == kind:
            yield self
        for child in self.children:
            yield from child.walk(kind)

    def content(self) -> str:
        """Concatenate literal text runs for audit. Not a rich clipboard format."""
        return ''.join(node.text for node in self.walk('text'))


@dataclass(frozen=True)
class Diagnostic:
    code: str
    location: str


@dataclass
class Document:
    edition: str
    source_sha256: str | None
    revision: str
    sections: list[Node] = field(default_factory=list)
    diagnostics: list[Diagnostic] = field(default_factory=list)
    schema: int = 1

    def walk(self, kind: str | None = None) -> Iterator[Node]:
        for section in self.sections:
            yield from section.walk(kind)

    def warn(self, code: str, location: str) -> None:
        self.diagnostics.append(Diagnostic(code, location))

    def serialize(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, sort_keys=True, separators=(',', ':'))
