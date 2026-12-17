"""Write Turtle in mapping order, one property per line."""

import json
import re
from contextlib import contextmanager

from rdflib import Literal, RDF, URIRef

from .constants import RML


INDENT = "\t"
# Use prefixed names for simple local names. Other IRIs can be written verbatim.
LOCAL_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*")


def string_literal(value):
    if "\n" not in value:
        return json.dumps(value, ensure_ascii=False)
    quote = "'''" if '"' in value and "'" not in value else '"""'
    lines = [json.dumps(line, ensure_ascii=False)[1:-1] for line in value.split("\n")]
    if quote == "'''":
        lines = [line.replace(r'\"', '"') for line in lines]
    return quote + "\n".join(lines) + quote


class TurtleWriter:
    def __init__(self, namespaces):
        self.namespaces = sorted(namespaces.items(), key=lambda item: -len(item[1]))
        self.prefixes = {}
        self.statements = []

    def iri(self, value):
        text = str(value)
        for prefix, namespace in self.namespaces:
            if text.startswith(namespace):
                local = text[len(namespace):]
                if not local or LOCAL_NAME.fullmatch(local) and not local.endswith("."):
                    self.prefixes[prefix] = namespace
                    return f"{prefix}:{local}"
        return value.n3()

    def value(self, value):
        if isinstance(value, URIRef):
            return self.iri(value)
        if isinstance(value, Literal):
            text = string_literal(str(value))
            if value.language:
                return f"{text}@{value.language}"
            if value.datatype:
                return f"{text}^^{self.iri(value.datatype)}"
            return text
        raise TypeError(f"Unsupported Turtle value: {value!r}")

    def block(self):
        return TurtleBlock(self)

    def statement(self, name, block):
        if not block.lines:
            return
        first, *properties = block.lines
        lines = [f"{self.iri(name)} {first}"]
        lines.extend(INDENT + line for line in properties)
        self.statements.append("\n".join(lines) + " .")

    def render(self):
        prefix_lines = [
            f"@prefix {prefix}: <{namespace}> ."
            for prefix, namespace in self.prefixes.items()
        ]
        sections = ["\n".join(prefix_lines), *self.statements]
        return "\n\n".join(section for section in sections if section) + "\n"


class TurtleBlock:
    def __init__(self, writer):
        self.writer = writer
        self.lines = []
        self.uses_references = False

    def _line(self, predicate, lines):
        name = "a" if predicate == RDF.type else self.writer.iri(predicate)
        if self.lines:
            self.lines[-1] += " ;"
        first, *rest = lines
        self.lines.extend((f"{name} {first}", *rest))

    def property(self, predicate, value):
        lines = value.inline_lines() if isinstance(value, TurtleBlock) else [self.writer.value(value)]
        self._line(predicate, lines)
        if predicate in (RML.reference, RML.template):
            self.uses_references = True
        elif predicate not in (RML.parentMap, RML.logicalTarget) and isinstance(value, TurtleBlock):
            self.uses_references |= value.uses_references

    def types(self, *classes):
        self._line(RDF.type, [", ".join(self.writer.iri(klass) for klass in classes)])

    @contextmanager
    def nested(self, predicate, klass=None):
        child = self.writer.block()
        if klass is not None:
            child.types(klass)
        yield child
        self.property(predicate, child)

    def collection(self, predicate, values):
        if values:
            items = []
            for value in values:
                lines = value.inline_lines() if isinstance(value, TurtleBlock) else [self.writer.value(value)]
                items.extend(INDENT + line for line in lines)
            self._line(predicate, ["(", *items, ")"])
            self.uses_references |= any(
                isinstance(value, TurtleBlock) and value.uses_references for value in values
            )
        else:
            self._line(predicate, ["()"])

    def inline_lines(self):
        # A logical line can contain literal newlines. Indent its first line only.
        return ["[", *(INDENT + line for line in self.lines), "]"] if self.lines else ["[]"]
