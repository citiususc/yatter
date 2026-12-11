"""Logical sources and targets for the current RML vocabularies."""

from pathlib import PurePosixPath
from urllib.parse import urlsplit

from rdflib import Literal, Namespace

from . import constants as c
from .errors import InvalidMappingError
from .standard_document import RML, absolute_iri, keys, mapping, sequence

CSVW = Namespace(c.CSVW_NAMESPACE)
D2RQ = Namespace(c.D2RQ_NAMESPACE)
FORMATS = Namespace(c.FORMATS_NAMESPACE)
SD = Namespace(c.SPARQL_SERVICE_NAMESPACE)
TD = Namespace(c.WOT_TD_NAMESPACE)
HCTL = Namespace(c.WOT_HCTL_NAMESPACE)
SECURITY = Namespace(c.WOT_SECURITY_NAMESPACE)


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


def file_block(writer, spec, access, kind):
    block = writer.block()
    block.types(RML.FilePath, kind)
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


class Targets:
    def __init__(self, document):
        self.document = document
        self.turtle = document.turtle
        definitions = document.data.get(c.YARRRML_TARGETS)
        self.named = {}
        for name, spec in mapping(definitions if definitions is not None else {}, c.YARRRML_TARGETS).items():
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
            if isinstance(target, str) and target in self.named:
                node = self.named[target]
            else:
                if isinstance(target, str) and not any(char in target for char in "./~"):
                    raise InvalidMappingError(f"Undefined target: {target}")
                node = self.build(target)
            owner.property(RML.logicalTarget, node)

    def build(self, value):
        if isinstance(value, dict):
            spec = value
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
        node = self.turtle.block()
        node.types(RML.LogicalTarget)
        if kind in {"sparql", "sd"}:
            target = self.turtle.block()
            target.types(SD.Service)
            target.property(SD.endpoint, absolute_iri(access, "SPARQL target"))
            target.property(SD.supportedLanguage, SD.SPARQL11Update)
        elif kind == "localfile":
            target = file_block(self.turtle, spec, access, RML.Target)
        else:
            raise InvalidMappingError(f"Unknown target type: {kind!r}")

        compression_value = spec.get(c.YARRRML_COMPRESSION)
        path = access
        if compression_value is not None:
            target.property(RML.compression, compression(compression_value))
            path = path.removesuffix(c.STANDARD_COMPRESSION[compression_value])
        file_format = spec.get(c.YARRRML_SERIALIZATION)
        if file_format is None:
            file_format = c.TARGET_EXTENSIONS.get(PurePosixPath(path).suffix.lower(), "nquads")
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
        return node


class Sources:
    def __init__(self, document):
        self.document = document
        self.turtle = document.turtle
        definitions = document.data.get(c.YARRRML_SOURCES)
        self.definitions = mapping(definitions if definitions is not None else {}, c.YARRRML_SOURCES)
        self.named = {}
        self.resolving = set()
        self.wot_index = 0

    def resolve(self, name):
        if name in self.resolving:
            raise InvalidMappingError(f"Circular view dependency: {name}")
        if name not in self.named:
            if name not in self.definitions:
                raise InvalidMappingError(f"Undefined source: {name}")
            self.resolving.add(name)
            self.named[name] = self.build(self.definitions[name], name)
            self.resolving.remove(name)
        return self.named[name]

    def references(self, value):
        if value is None:
            return []
        if isinstance(value, list) and len(value) == 2 and all(isinstance(item, str) for item in value):
            first, second = value
            if (first not in self.definitions and second not in self.definitions
                    and "~" not in second and ("~" in first or "." in first)):
                value = [value]
        result = []
        for source in sequence(value):
            if isinstance(source, str) and "~" not in source:
                result.extend(self.resolve(source))
            else:
                result.extend(self.build(source))
        return result

    def build(self, value, name=None):
        if isinstance(value, dict):
            spec = keys(value, c.YARRRML_NULL_VALUES)
        else:
            shortcut = sequence(value)
            if len(shortcut) not in (1, 2):
                raise InvalidMappingError("A source shortcut requires access and an optional iterator")
            access, formulation = split_access(require_access(shortcut[0], "A source"))
            spec = {c.YARRRML_ACCESS: access}
            if formulation is not None:
                spec[c.YARRRML_REFERENCE_FORMULATION] = formulation
            if len(shortcut) == 2:
                spec[c.YARRRML_ITERATOR] = shortcut[1]

        if c.YARRRML_VIEW_ON in spec:
            block = self.views.build(spec, name)
            return [self.named_source(name, block) if name is not None else block]

        accesses = sequence(spec.get(c.YARRRML_ACCESS))
        if not accesses:
            raise InvalidMappingError("A source requires an access")
        results = []
        formulations = set()
        for index, value in enumerate(accesses):
            access = require_access(value, "A source")
            kind = spec.get(c.YARRRML_TYPE, self.infer_type(access, spec))
            formulation = self.formulation(spec, access, kind)
            formulations.add(formulation)
            local_name = name if len(accesses) == 1 else f"{name}_{index}"
            block = self.source(spec, access, kind, formulation)
            results.append(self.named_source(local_name, block) if name is not None else block)
        if len(formulations) > 1:
            raise InvalidMappingError("Access values must have the same reference formulation")
        return results

    def named_source(self, name, block):
        rule = self.document.rule(name)
        self.turtle.statement(rule, block)
        return rule

    @staticmethod
    def infer_type(access, spec):
        if access.startswith("jdbc:") or c.YARRRML_TABLE in spec or c.YARRRML_CREDENTIALS in spec:
            return None
        if access.startswith(("http://", "https://")):
            return "remotefile"
        return "localfile"

    @staticmethod
    def formulation(spec, access, kind):
        name = spec.get(c.YARRRML_REFERENCE_FORMULATION)
        if name is None:
            if c.YARRRML_TABLE in spec:
                name = "sql2008table"
            elif kind in {"sparql", "sd"}:
                name = "sparqlcsv"
            elif kind not in {"localfile", "remotefile", "wot"}:
                name = "sql2008query"
            else:
                extension = PurePosixPath(urlsplit(access).path).suffix.lower()
                name = c.SOURCE_EXTENSIONS.get(extension)
        if name is None:
            raise InvalidMappingError(f"No reference formulation for {access!r}")
        if not isinstance(name, str):
            raise InvalidMappingError(f"Invalid reference formulation: {name!r}")
        return RML[choice(c.STANDARD_REFERENCE_FORMULATIONS, "reference formulation", name.lower())]

    def source(self, spec, access, kind, formulation):
        logical_source = self.turtle.block()
        logical_source.types(RML.LogicalSource)
        source_iri = None
        if kind == "wot":
            source_iri, source = self.wot_source(spec, access)
        elif kind in {"sparql", "sd"}:
            source = self.turtle.block()
            source.types(SD.Service)
            source.property(SD.endpoint, absolute_iri(access, "SPARQL source"))
            source.property(SD.supportedLanguage, SD.SPARQL11Query)
        elif kind == "remotefile" and spec.get(c.YARRRML_DELIMITER) in (None, ","):
            source_iri = absolute_iri(access, "Remote source")
            source = self.turtle.block()
        elif kind in {"localfile", "remotefile"}:
            source = self.file_source(spec, access)
        else:
            source = self.database(spec, access, kind)

        for null in sequence(spec.get(c.YARRRML_NULL_VALUES, [])):
            if null is None:
                c.logger.warning("Ignoring YAML null in nullValues. Quote it to match a literal value.")
            else:
                source.property(RML.null, Literal(str(null)))
        if c.YARRRML_ENCODING in spec:
            source.property(RML.encoding, encoding(spec[c.YARRRML_ENCODING]))
        if c.YARRRML_COMPRESSION in spec:
            source.property(RML.compression, compression(spec[c.YARRRML_COMPRESSION]))

        if source_iri is not None:
            self.turtle.statement(source_iri, source)
        logical_source.property(RML.source, source_iri if source_iri is not None else source)
        logical_source.property(RML.referenceFormulation, formulation)
        iterator = spec.get(c.YARRRML_ITERATOR, spec.get(c.YARRRML_QUERY, spec.get(c.YARRRML_TABLE)))
        if iterator is not None:
            logical_source.property(RML.iterator, Literal(iterator))
        return logical_source

    def file_source(self, spec, access):
        delimiter = spec.get(c.YARRRML_DELIMITER)
        if delimiter in (None, ","):
            return file_block(self.turtle, spec, access, RML.Source)

        source = self.turtle.block()
        source.types(RML.Source, CSVW.Table)
        source.property(CSVW.url, Literal(access))
        with source.nested(CSVW.dialect, CSVW.Dialect) as dialect:
            dialect.property(CSVW.delimiter, Literal(delimiter))
        return source

    def database(self, spec, access, kind):
        resource = self.turtle.block()
        resource.types(D2RQ.Database, RML.Source)
        resource.property(D2RQ.jdbcDSN, Literal(access))
        driver = c.STANDARD_DATABASE_DRIVERS.get(kind)
        if driver is not None:
            resource.property(D2RQ.jdbcDriver, Literal(driver))
        elif kind is not None:
            c.logger.warning("Unknown database type %s. Omitting its JDBC driver.", kind)
        credentials = mapping(spec.get(c.YARRRML_CREDENTIALS, {}), "Database credentials")
        for key in (c.YARRRML_USERNAME, c.YARRRML_PASSWORD):
            if key in credentials:
                resource.property(D2RQ[key], Literal(credentials[key]))
        return resource

    def wot_source(self, spec, access):
        thing_iri = self.document.rule(f"wot_{self.wot_index}")
        affordance_iri = self.document.rule(f"propertyAffordance_{self.wot_index}")
        self.wot_index += 1

        thing = self.turtle.block()
        thing.types(TD.Thing)
        thing.property(TD.hasPropertyAffordance, affordance_iri)
        for scheme in sequence(spec.get(c.YARRRML_SECURITY, "none")):
            if isinstance(scheme, str):
                scheme = {c.YARRRML_TYPE: scheme}
            scheme = mapping(scheme, "WoT security scheme")
            scheme_type = choice({
                "none": SECURITY.NoSecurityScheme, "apikey": SECURITY.APISecurityScheme
            }, "WoT security scheme", scheme.get(c.YARRRML_TYPE))
            with thing.nested(TD.hasSecurityConfiguration, scheme_type) as configuration:
                for key in ("in", "name", "value"):
                    if key in scheme:
                        configuration.property(SECURITY[key], Literal(scheme[key]))
        self.turtle.statement(thing_iri, thing)

        affordance = self.turtle.block()
        affordance.types(TD.PropertyAffordance)
        with affordance.nested(TD.hasForm, TD.Form) as form:
            form.property(HCTL.hasTarget, Literal(access))
            if c.YARRRML_CONTENT_TYPE in spec:
                form.property(HCTL.forContentType, Literal(spec[c.YARRRML_CONTENT_TYPE]))
            operation = spec.get(c.YARRRML_OPERATION_TYPE, "read")
            operation = choice({"read": TD.readproperty, "write": TD.writeproperty}, "WoT operation", operation)
            form.property(HCTL.hasOperationType, operation)
        return affordance_iri, affordance
