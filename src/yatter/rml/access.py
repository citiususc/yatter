"""Access shortcuts and RML file options shared by sources and targets."""

from pathlib import PurePosixPath

from rdflib import Literal, Namespace

from .. import constants as c
from ..errors import InvalidMappingError
from .document import RML

FORMATS = Namespace(c.FORMATS_NAMESPACE)
SD = Namespace(c.SPARQL_SERVICE_NAMESPACE)


def choice(values, name, key):
    try:
        return values[key]
    except (KeyError, TypeError):
        raise InvalidMappingError(f"Unknown {name}: {key!r}") from None


def require_access(value, owner):
    if not isinstance(value, str) or not value:
        raise InvalidMappingError(f"{owner} requires a non-empty access")
    return value


def split_access(value):
    access, separator, suffix = value.rpartition("~")
    if not separator or any(char in suffix for char in "/."):
        return value, None
    return access, suffix


def file_block(writer, spec, access):
    block = writer.block()
    block.types(RML.FilePath)
    block.property(RML.path, Literal(access))
    root = choice(c.STANDARD_ROOTS, "root", spec.get(c.YARRRML_ROOT, "mapping"))
    block.property(RML.root, RML[root])
    return block


def compression(value):
    choice(c.STANDARD_COMPRESSION, "compression", value)
    return RML[value]


def encoding(value):
    if not isinstance(value, str) or value.lower() not in ("utf-8", "utf-16"):
        raise InvalidMappingError(f"Unknown encoding: {value!r}")
    return RML[value.upper()]


def infer_serialization(access):
    for extension in c.STANDARD_COMPRESSION.values():
        if access.lower().endswith(extension):
            access = access[:-len(extension)]
            break
    return c.TARGET_EXTENSIONS.get(PurePosixPath(access).suffix.lower(), "nquads")
