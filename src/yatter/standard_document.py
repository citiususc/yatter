"""Document-wide names, prefixes and expressions for the YARRRML standard."""

import re
from collections.abc import Mapping

from rdflib import Namespace, URIRef

from . import constants as c
from .constants import RML
from .errors import InvalidMappingError
from .turtle import TurtleWriter

RML_FN = Namespace(c.RML_FUNCTION_NAMESPACE)
# Turtle PN_PREFIX and RFC 3987 iunreserved.
PN_CHARS_BASE = (
    "A-Za-z\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u02ff\u0370-\u037d"
    "\u037f-\u1fff\u200c-\u200d\u2070-\u218f\u2c00-\u2fef"
    "\u3001-\ud7ff\uf900-\ufdcf\ufdf0-\ufffd\U00010000-\U000effff"
)
PN_CHARS = PN_CHARS_BASE + "_0-9\u00b7\u0300-\u036f\u203f-\u2040-"
PREFIX_NAME = re.compile(rf"[{PN_CHARS_BASE}](?:[.{PN_CHARS}]*[{PN_CHARS}])?")
ABSOLUTE_IRI = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
REFERENCE = re.compile(r"\$\((?:\\.|[^\\)])*\)")
REFERENCE_ESCAPE = re.compile(r"\\([():\\])")
IUNRESERVED = re.compile(
    r"[-A-Za-z0-9._~\u00a0-\ud7ff\uf900-\ufdcf\ufdf0-\uffef"
    r"\U00010000-\U000dfffd\U000e1000-\U000efffd]"
)


def sequence(value):
    return value if isinstance(value, list) else [value]


def mapping(value, name):
    if not isinstance(value, Mapping):
        raise InvalidMappingError(f"{name} must be a YAML mapping")
    return value


def keys(value, *canonical):
    """Expand aliases only in the positions where they are keys."""
    aliases = {
        alias: key for key in canonical for alias in c.YARRRML_ALIASES[key]
    }
    result = {}
    for key, item in value.items():
        name = aliases.get(key, key)
        if name in result:
            c.logger.warning("Both %s and a shortcut are present. Using the last value.", name)
        result[name] = item
    return result


def iri(value, name):
    if not isinstance(value, str) or re.search(r'[\s<>"{}|\\^`\x00-\x1f]', value):
        raise InvalidMappingError(f"Invalid IRI for {name}: {value!r}")
    return URIRef(value)


def absolute_iri(value, name):
    result = iri(value, name)
    if not ABSOLUTE_IRI.match(result):
        raise InvalidMappingError(f"{name} must be an absolute IRI")
    return result


def _local_name(name):
    """Encode characters outside iunreserved (RFC 3987)."""
    return "".join(
        char if IUNRESERVED.fullmatch(char) and (ord(char) & 0xFFFF) < 0xFFFE
        else "".join(f"%{byte:02X}" for byte in char.encode("utf-8"))
        for char in str(name)
    )


class Document:
    def __init__(self, data):
        self.data = keys(mapping(data if data is not None else {}, "Document"),
                         c.YARRRML_MAPPINGS, c.YARRRML_SOURCES, c.YARRRML_TARGETS,
                         c.YARRRML_AUTHORS)
        self.rule_base = self.base(self.data, c.YARRRML_RULE_BASE)
        self.mapping_base = self.base(self.data, c.YARRRML_BASE)
        self.names = set()
        self.prefixes = dict(c.YARRRML_PREDEFINED_PREFIXES)
        self.prefixes.update({
            "ex": "http://example.org/", "rml": c.RML_NAMESPACE,
            "rml-fn": c.RML_FUNCTION_NAMESPACE, "grel": c.GREL_NAMESPACE,
            "d2rq": c.D2RQ_NAMESPACE, "formats": c.FORMATS_NAMESPACE,
        })
        declared = self.data.get(c.YARRRML_PREFIXES)
        for prefix, namespace in mapping({} if declared is None else declared, c.YARRRML_PREFIXES).items():
            if not isinstance(prefix, str) or not PREFIX_NAME.fullmatch(prefix):
                raise InvalidMappingError(f"Invalid prefix name: {prefix!r}")
            self.prefixes[prefix] = iri(namespace, f"prefix {prefix}")

        output_prefixes = {
            prefix: str(namespace) for prefix, namespace in self.prefixes.items()
            if ABSOLUTE_IRI.match(namespace)
        }
        output_prefixes.update({
            "rml": c.RML_NAMESPACE, "rdf": c.RDF_NAMESPACE, "xsd": c.XSD_NAMESPACE,
            "td": c.WOT_TD_NAMESPACE, "hctl": c.WOT_HCTL_NAMESPACE,
            "wotsec": c.WOT_SECURITY_NAMESPACE,
        })
        self.turtle = TurtleWriter(output_prefixes)

    @staticmethod
    def base(data, key):
        return absolute_iri(data[key], key) if key in data else None

    def rule(self, name):
        rule_iri = self.rule_iri(name)
        if rule_iri in self.names:
            raise InvalidMappingError(f"Duplicate rule name: {name}")
        self.names.add(rule_iri)
        return rule_iri

    def rule_iri(self, name):
        # Rule names always replace the fragment, including for non-HTTP bases.
        base = str(self.rule_base).split("#", 1)[0] if self.rule_base else ""
        return URIRef(f"{base}#{_local_name(name)}")

    def expand(self, text):
        prefix, colon, local = text.partition(":")
        if colon and prefix in self.prefixes and not local.startswith("//") and not local[:1].isspace():
            return str(self.prefixes[prefix]) + local
        return text

    def expression(self, value):
        text = self.expand(value)
        matches = list(REFERENCE.finditer(text))
        if not matches:
            return RML.constant, text.replace(r"\:", ":")
        if len(matches) == 1 and matches[0].span() == (0, len(text)):
            return RML.reference, REFERENCE_ESCAPE.sub(r"\1", text[2:-1])

        start, parts = 0, []
        for match in matches:
            constant = text[start:match.start()].replace(r"\:", ":")
            reference = REFERENCE_ESCAPE.sub(r"\1", match[0][2:-1])
            parts.extend((self.escape_template(constant), "{", self.escape_template(reference), "}"))
            start = match.end()
        parts.append(self.escape_template(text[start:].replace(r"\:", ":")))
        return RML.template, "".join(parts)

    @staticmethod
    def escape_template(text):
        return re.sub(r"[{}\\]", lambda match: "\\" + match[0], text)
