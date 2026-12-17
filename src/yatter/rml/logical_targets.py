"""Compile named and inline YARRRML targets to RML."""

from rdflib import Literal, Namespace

from .. import constants as c
from ..errors import InvalidMappingError
from .access import (
    FORMATS, SD, choice, compression, encoding, file_block, infer_serialization,
    require_access, split_access,
)
from .document import RML, absolute_iri, keys, mapping, sequence
from .dynamic_targets import DynamicTargets
from .http_request import REQUEST_CLASSES
from .incremental import write_ldes


class LogicalTargets:
    def __init__(self, document, http):
        self.document = document
        self.turtle = document.turtle
        self.http = http
        definitions = document.data.get(c.YARRRML_TARGETS)
        self.named = {}
        self.dynamic = DynamicTargets(document, http)
        for name, spec in mapping(definitions if definitions is not None else {}, c.YARRRML_TARGETS).items():
            if isinstance(spec, dict) and "source" in spec:
                self.dynamic.declare(name, spec)
                continue
            rule = self.document.rule(name)
            self.turtle.statement(rule, self.build(spec))
            self.named[name] = rule

    def attach(self, owner, value):
        if value is None:
            return
        if isinstance(value, list) and 1 < len(value) <= 3:
            access, serialization = value[:2]
            if isinstance(access, str) and access not in self.named and (
                serialization is None or isinstance(serialization, str) and serialization in c.STANDARD_OUTPUT_FORMATS
            ):
                value = [value]
        for target in sequence(value):
            if self.dynamic.attach(owner, target):
                continue
            if isinstance(target, str) and target in self.named:
                node = self.named[target]
            else:
                if isinstance(target, str) and not any(char in target for char in "./~"):
                    raise InvalidMappingError(f"Undefined target: {target}")
                node = self.build(target)
            owner.property(RML.logicalTarget, node)

    def build(self, value):
        if isinstance(value, dict):
            spec = keys(value, allowed=(
                c.YARRRML_ACCESS, c.YARRRML_TYPE, c.YARRRML_SERIALIZATION, c.YARRRML_COMPRESSION,
                c.YARRRML_ENCODING, c.YARRRML_MODE, c.YARRRML_ROOT, "ldes", "headers", "methodName",
                "rel", "authentication",
            ))
        else:
            shortcut = sequence(value)
            if not 1 <= len(shortcut) <= 3:
                raise InvalidMappingError("A target shortcut requires one to three values")
            access, kind = split_access(require_access(shortcut[0], "A target"))
            spec = {c.YARRRML_ACCESS: access}
            if kind is not None:
                spec[c.YARRRML_TYPE] = kind
            spec.update({key: value for key, value in zip(
                (c.YARRRML_SERIALIZATION, c.YARRRML_COMPRESSION), shortcut[1:]
            ) if value is not None})

        access = require_access(spec.get(c.YARRRML_ACCESS), "A target")
        kind = spec.get(c.YARRRML_TYPE, "localfile")
        if not isinstance(kind, str):
            raise InvalidMappingError(f"Unknown target type: {kind!r}")
        node = self.turtle.block()
        node.types(RML.LogicalTarget)
        if kind in REQUEST_CLASSES:
            target = self.http.request(spec, access, kind, RML.Target)
        elif kind in {"sparql", "sd"}:
            target = self.turtle.block()
            target.types(SD.Service)
            target.property(SD.endpoint, absolute_iri(access, "SPARQL target"))
            target.property(SD.supportedLanguage, SD.SPARQL11Update)
        elif kind == "localfile":
            target = file_block(self.turtle, spec, access)
        elif kind in {"void", "dcat"}:
            namespace = Namespace(c.VOID_NAMESPACE if kind == "void" else c.DCAT_NAMESPACE)
            target = self.turtle.block()
            target.types(namespace.Dataset)
            target.property(namespace.dataDump, absolute_iri(access, "RDF dump target"))
        else:
            raise InvalidMappingError(f"Unknown target type: {kind!r}")

        compression_value = spec.get(c.YARRRML_COMPRESSION)
        if compression_value is not None:
            target.property(RML.compression, compression(compression_value))
        file_format = spec.get(c.YARRRML_SERIALIZATION)
        if file_format is None:
            file_format = infer_serialization(access) if kind == "localfile" else "nquads"
        node.property(RML.serialization, FORMATS[choice(
            c.STANDARD_OUTPUT_FORMATS, "serialization", file_format
        )])
        if c.YARRRML_ENCODING in spec:
            charset = encoding(spec[c.YARRRML_ENCODING])
            target.property(RML.encoding, charset)
            if file_format == "nquads" and charset != RML["UTF-8"]:
                c.logger.warning("N-Quads requires UTF-8 encoding")
        if c.YARRRML_MODE in spec:
            mode = spec[c.YARRRML_MODE]
            target.property(RML.mode, RML[choice(c.STANDARD_TARGET_MODES, "target mode", mode)])
            if mode in {"append", "appendread"} and file_format in {"jsonld", "rdfjson", "rdfxml"}:
                c.logger.warning("Appending to a %s target can make the serialization invalid", file_format)
        node.property(RML.target, target)
        if "ldes" in spec:
            write_ldes(self.document, node, spec["ldes"])
        return node
