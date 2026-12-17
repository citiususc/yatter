"""Generate logical target descriptions from source records."""

from pathlib import PurePosixPath

from rdflib import Literal, Namespace, RDF, URIRef

from . import constants as c
from .errors import InvalidMappingError
from .http_request import HTV, REQUEST_CLASSES, RMLE
from .incremental import LDES, LDES_PATHS, RMLT
from .standard_document import REFERENCE, RML, mapping, sequence

SD = Namespace(c.SPARQL_SERVICE_NAMESPACE)
FN = Namespace(c.RML_FUNCTION_NAMESPACE)
KINDS = ("localfile", "sparql", "sd", *REQUEST_CLASSES)


class DynamicTargets:
    def __init__(self, targets):
        self.targets = targets
        self.document = targets.document
        self.turtle = self.document.turtle
        self.definitions = {}
        self.source = None

    def declare(self, name, spec):
        self.definitions[name] = mapping(spec, "Dynamic target")

    def expression(self, owner, text, literal=False):
        if isinstance(text, Literal):
            owner.property(RML.constant, text)
            return
        if not isinstance(text, str):
            raise InvalidMappingError("A dynamic target expression must be a string")
        predicate, value = self.document.expression(text)
        term = Literal(value) if literal or predicate != RML.constant else URIRef(value)
        owner.property(predicate, term)
        if literal and predicate == RML.template:
            owner.property(RML.termType, RML.Literal)
        elif not literal and predicate == RML.reference:
            owner.property(RML.termType, RML.IRI)

    def attach(self, owner, value):
        if not isinstance(value, str):
            return False
        if value in self.definitions:
            spec = self.definitions[value]
            if self.source not in spec["resolvedSources"]:
                raise InvalidMappingError(f"Dynamic target {value!r} must be referenced by an ID expression from another source")
            value = spec["id"]
        elif not self.definitions or not REFERENCE.search(value):
            return False
        with owner.nested(RMLE.logicalTargetMap, RMLE.LogicalTargetMap) as target:
            self.expression(target, value)
        return True

    def generate(self, sources):
        for name, spec in self.definitions.items():
            source_name = spec.get("source")
            if not isinstance(source_name, str):
                raise InvalidMappingError(f"Dynamic target {name!r} requires a named source")
            resolved = sources.resolve(source_name)
            if len(resolved) != 1:
                raise InvalidMappingError(f"Dynamic target {name!r} requires exactly one source")
            source = resolved[0]
            access = spec.get(c.YARRRML_ACCESS)
            if not isinstance(access, str):
                raise InvalidMappingError(f"Dynamic target {name!r} requires access")
            references = dict.fromkeys(match[0] for match in REFERENCE.finditer(access))
            identifier = spec.get("id", "_".join((str(name), *references)))
            self.definitions[name] = {**spec, "id": identifier, "resolvedSources": resolved}
            destination = identifier + "_destination"
            kind = spec.get(c.YARRRML_TYPE, "localfile")
            if not isinstance(kind, str):
                raise InvalidMappingError(f"Invalid dynamic target type: {kind!r}")
            if REFERENCE.search(kind):
                for variant in KINDS:
                    if variant != "linkedhttprequest" or "rel" in spec:
                        self.write_target(name, source, identifier, destination, spec, access,
                                          variant, guard=(kind, variant))
            else:
                self.write_target(name, source, identifier, destination, spec, access, kind)

    def write_target(self, name, source, identifier, destination, spec, access, kind, guard=None):
        suffix = f"_{kind}" if guard is not None else ""
        logical_classes = [RML.LogicalTarget]
        if "ldes" in spec:
            logical_classes.append(RMLT.EventStreamTarget)
        logical = self.generator(source, identifier, logical_classes, guard)
        self.predicate(logical, RML.target, destination)
        serialization = spec.get(c.YARRRML_SERIALIZATION)
        if serialization is None:
            compression = c.STANDARD_COMPRESSION.get(spec.get(c.YARRRML_COMPRESSION), "")
            path = access.removesuffix(compression)
            serialization = (
                c.TARGET_EXTENSIONS.get(PurePosixPath(path).suffix.lower(), "nquads")
                if kind == "localfile" else "nquads"
            )
        self.choose(logical, RML.serialization, serialization,
                    {key: c.FORMATS_NAMESPACE + value for key, value in c.STANDARD_OUTPUT_FORMATS.items()})
        if "ldes" in spec:
            self.event_stream(name + suffix, logical, source, identifier, spec["ldes"], guard)
        self.turtle.statement(self.document.rule(f"{name}_logicalTarget{suffix}"), logical)

        if kind in REQUEST_CLASSES:
            target = self.http_destination(name + suffix, source, destination, spec, access, kind, guard)
        elif kind in {"sparql", "sd"}:
            target = self.generator(source, destination, [SD.Service], guard)
            self.predicate(target, SD.endpoint, access)
            self.predicate(target, SD.supportedLanguage, str(SD.SPARQL11Update))
        elif kind == "localfile":
            target = self.generator(source, destination, [RML.FilePath], guard)
            self.predicate(target, RML.path, access, literal=True)
            root = spec.get(c.YARRRML_ROOT, "mapping")
            self.choose(target, RML.root, root,
                        {key: c.RML_NAMESPACE + value for key, value in c.STANDARD_ROOTS.items()})
        else:
            raise InvalidMappingError(f"Unsupported dynamic target type: {kind!r}")
        for key, prop, values in (
            (c.YARRRML_COMPRESSION, RML.compression, {value: value for value in c.STANDARD_COMPRESSION}),
            (c.YARRRML_ENCODING, RML.encoding, {"utf-8": "UTF-8", "utf-16": "UTF-16"}),
            (c.YARRRML_MODE, RML.mode, c.STANDARD_TARGET_MODES),
        ):
            if key in spec:
                self.choose(target, prop, spec[key], {key: c.RML_NAMESPACE + val for key, val in values.items()})
        self.turtle.statement(self.document.rule(f"{name}_target{suffix}"), target)

    def event_stream(self, name, owner, source, identifier, description, guard):
        spec = mapping(description, "LDES target")
        stream_id = identifier + "_event_stream"
        stream = self.generator(source, stream_id, [LDES.EventStream], guard)
        self.predicate(owner, RMLT.ldesBaseIRI, spec.get("id"))
        self.predicate(owner, RMLT.ldes, stream_id)
        immutable = spec.get("generateImmutableIRI", False)
        if not isinstance(immutable, bool):
            raise InvalidMappingError("generateImmutableIRI must be a boolean")
        if immutable:
            self.predicate(owner, RMLT.ldesGenerateImmutableIRI, Literal(True))
        for key, (prop, default) in LDES_PATHS.items():
            value = spec.get(key, default)
            if value is not None:
                self.predicate(stream, prop, value)
        self.turtle.statement(self.document.rule(f"{name}_event_stream"), stream)

    def http_destination(self, name, source, identifier, spec, access, kind, guard):
        target = self.generator(source, identifier, [RML.Target, REQUEST_CLASSES[kind]], guard)
        if kind == "linkedhttprequest":
            self.predicate(target, RMLE.linkingAbsoluteURI, access, literal=True)
            self.predicate(target, RMLE.linkRelation, spec.get("rel"), literal=True)
        else:
            self.predicate(target, HTV.absoluteURI, access, literal=True)
        if "methodName" in spec:
            self.predicate(target, HTV.methodName, spec["methodName"], literal=True)
        if "authentication" in spec:
            choices = {key: str(node) for key, node in self.targets.http.authentications.items()}
            self.choose(target, RMLE.userAuthentication, spec["authentication"], choices)
        if "headers" in spec:
            headers = sequence(spec["headers"])
            head = str(RDF.nil) if not headers else f"{identifier}_list_0"
            self.predicate(target, HTV.headers, head)
            for index, value in enumerate(headers):
                header = mapping(value, "HTTP header")
                entry_id = f"{identifier}_header_{index}"
                entry = self.generator(source, entry_id, [HTV.RequestHeader], guard)
                self.predicate(entry, HTV.fieldName, header.get("name"), literal=True)
                self.predicate(entry, HTV.fieldValue, header.get("value"), literal=True)
                self.turtle.statement(self.document.rule(f"{name}_header_{index}"), entry)
                list_item = self.generator(source, f"{identifier}_list_{index}", [], guard)
                self.predicate(list_item, RDF.first, entry_id)
                tail = str(RDF.nil) if index + 1 == len(headers) else f"{identifier}_list_{index + 1}"
                self.predicate(list_item, RDF.rest, tail)
                self.turtle.statement(self.document.rule(f"{name}_header_list_{index}"), list_item)
        return target

    def generator(self, source, identifier, classes, guard=None):
        block = self.turtle.block()
        block.types(RML.TriplesMap)
        block.property(RML.logicalSource, source)
        with block.nested(RML.subjectMap) as subject:
            self.expression(subject, identifier)
            subject.property(RML.logicalTarget, RMLE.ThisMapping)
            for klass in classes:
                subject.property(RML["class"], klass)
            if guard is not None:
                self.guard(subject, *guard)
        return block

    def guard(self, owner, selection, choice):
        with owner.nested(RML.condition) as condition:
            with condition.nested(RML.functionExecution) as execution:
                execution.property(RML.function, FN.equals)
                for parameter, value in ((FN.param, selection), (FN.compared, choice)):
                    with execution.nested(RML.input) as argument:
                        argument.property(RML.parameter, parameter)
                        with argument.nested(RML.inputValueMap) as expression:
                            self.expression(expression, value, literal=True)

    def choose(self, owner, predicate, expression, choices):
        if not isinstance(expression, str):
            raise InvalidMappingError(f"Invalid dynamic target value for {predicate}: {expression!r}")
        if REFERENCE.search(expression):
            for choice, iri in choices.items():
                self.predicate(owner, predicate, iri, guard=(expression, choice))
        elif expression in choices:
            self.predicate(owner, predicate, choices[expression])
        else:
            raise InvalidMappingError(f"Unknown dynamic target value for {predicate}: {expression!r}")

    def predicate(self, block, predicate, expression, literal=False, guard=None):
        with block.nested(RML.predicateObjectMap) as pair:
            if guard is None:
                pair.property(RML.predicate, predicate)
            else:
                with pair.nested(RML.predicateMap) as node:
                    node.property(RML.constant, predicate)
                    self.guard(node, *guard)
            with pair.nested(RML.objectMap) as obj:
                self.expression(obj, expression, literal=literal)


def read_dynamic_targets(graph, triples_maps, rule_name, read_expression, read_source):
    """Recognize the two generator rules used in YARRRML's dynamic target expansion."""
    generators = {
        rule_name(rule): rule for rule in triples_maps
        if any((subject, RML.logicalTarget, RMLE.ThisMapping) in graph
               for subject in graph.objects(rule, RML.subjectMap))
    }
    descriptions, consumed = {}, set()
    selections, serializations = {}, {}

    def guard(owner):
        condition = graph.value(owner, RML.condition)
        execution = graph.value(condition, RML.functionExecution) if condition is not None else None
        if execution is None or graph.value(execution, RML.function) != FN.equals:
            raise InvalidMappingError("A dynamic target generator requires an equality condition")
        parameters = {
            graph.value(node, RML.parameter): read_expression(graph.value(node, RML.inputValueMap))
            for node in graph.objects(execution, RML.input)
        }
        return parameters.get(FN.param), parameters.get(FN.compared)

    def properties(rule):
        result, conditional = {}, {}
        for pair in graph.objects(rule, RML.predicateObjectMap):
            prop = graph.value(pair, RML.predicate)
            obj = graph.value(pair, RML.objectMap)
            if prop is None:
                predicate_map = graph.value(pair, RML.predicateMap)
                if predicate_map is not None:
                    prop = graph.value(predicate_map, RML.constant)
                    selection, _ = guard(predicate_map)
                    if selection is None or conditional.setdefault(prop, selection) != selection:
                        raise InvalidMappingError("Inconsistent dynamic target property conditions")
                    continue
            if prop is None or obj is None or prop in result:
                raise InvalidMappingError("Unsupported predicate-object map in a dynamic target generator")
            result[prop] = read_expression(obj)
        return {**result, **conditional}

    for key, logical in generators.items():
        name, role, suffix = key.rpartition("_logicalTarget")
        if not role or suffix and suffix.removeprefix("_") not in KINDS:
            continue
        physical = generators.get(name + "_target" + suffix)
        if physical is None:
            raise InvalidMappingError(f"No physical generator for dynamic target {name!r}")
        subject = graph.value(logical, RML.subjectMap)
        destination = graph.value(physical, RML.subjectMap)
        source = graph.value(logical, RML.logicalSource)
        if source is None or source != graph.value(physical, RML.logicalSource):
            raise InvalidMappingError(f"Inconsistent source for dynamic target {name!r}")
        logical_properties = properties(logical)
        target_properties = properties(physical)
        if logical_properties.get(RML.target) != read_expression(destination):
            raise InvalidMappingError(f"Inconsistent destination for dynamic target {name!r}")
        spec = {"source": read_source(source), "id": read_expression(subject)}
        if RMLT.ldesBaseIRI in logical_properties:
            stream = generators.get(f"{name}{suffix}_event_stream")
            if stream is None or logical_properties.get(RMLT.ldes) != read_expression(
                graph.value(stream, RML.subjectMap)
            ):
                raise InvalidMappingError(f"Inconsistent event stream for dynamic target {name!r}")
            ldes = {"id": logical_properties[RMLT.ldesBaseIRI]}
            if RMLT.ldesGenerateImmutableIRI in logical_properties:
                ldes["generateImmutableIRI"] = logical_properties[RMLT.ldesGenerateImmutableIRI] == "true"
            stream_properties = properties(stream)
            for key, (prop, _) in LDES_PATHS.items():
                if prop in stream_properties:
                    ldes[key] = stream_properties[prop]
            spec["ldes"] = ldes
            consumed.add(stream)
        serialized = logical_properties.get(RML.serialization)
        if serialized is not None:
            formats = {c.FORMATS_NAMESPACE + local: name for name, local in c.STANDARD_OUTPUT_FORMATS.items()}
            spec["serialization"] = formats.get(serialized, serialized)
        if RML.path in target_properties:
            spec["access"] = target_properties[RML.path]
            root = target_properties.get(RML.root)
            if root is not None:
                roots = {c.RML_NAMESPACE + local: key for key, local in c.STANDARD_ROOTS.items()}
                spec["root"] = roots.get(root, root.removeprefix(c.RML_NAMESPACE))
        elif SD.endpoint in target_properties:
            spec["type"] = "sparql"
            spec["access"] = target_properties[SD.endpoint]
        else:
            linked = RMLE.linkingAbsoluteURI in target_properties
            spec["type"] = "linkedhttprequest" if linked else "directhttprequest"
            spec["access"] = target_properties.get(RMLE.linkingAbsoluteURI if linked else HTV.absoluteURI)
            for key, prop in (("rel", RMLE.linkRelation), ("methodName", HTV.methodName)):
                if prop in target_properties:
                    spec[key] = target_properties[prop]
            if RMLE.userAuthentication in target_properties:
                auth = target_properties[RMLE.userAuthentication]
                spec["authentication"] = auth if REFERENCE.search(auth) else rule_name(URIRef(auth))
            if HTV.headers in target_properties:
                headers = []
                tail = target_properties[HTV.headers]
                index = 0
                while tail != str(RDF.nil):
                    pair = generators.get(f"{name}{suffix}_header_list_{index}")
                    header = generators.get(f"{name}{suffix}_header_{index}")
                    if pair is None or header is None:
                        raise InvalidMappingError(f"Incomplete HTTP header list for dynamic target {name!r}")
                    pair_terms = properties(pair)
                    if (tail != read_expression(graph.value(pair, RML.subjectMap))
                            or pair_terms.get(RDF.first) != read_expression(graph.value(header, RML.subjectMap))
                            or RDF.rest not in pair_terms):
                        raise InvalidMappingError(f"Inconsistent HTTP header list for dynamic target {name!r}")
                    terms = properties(header)
                    headers.append({"name": terms[HTV.fieldName], "value": terms[HTV.fieldValue]})
                    consumed.update((pair, header))
                    tail = pair_terms[RDF.rest]
                    index += 1
                spec["headers"] = headers
        for key, prop in (("compression", RML.compression), ("encoding", RML.encoding), ("mode", RML.mode)):
            if prop in target_properties:
                value = target_properties[prop].removeprefix(c.RML_NAMESPACE)
                spec[key] = value if "$(" in value else value.lower()
        if suffix:
            selection, choice = guard(subject)
            if selection is None or choice != suffix[1:]:
                raise InvalidMappingError(f"Inconsistent target type condition for {name!r}")
            if selections.setdefault(name, selection) != selection:
                raise InvalidMappingError(f"Inconsistent target type expressions for {name!r}")
            spec["type"] = selection
            serializations.setdefault(name, set()).add(serialized)
        descriptions.setdefault(name, {}).update(spec)
        consumed.update((logical, physical))
    for name, formats in serializations.items():
        if len(formats) > 1:
            descriptions[name].pop("serialization", None)
    if consumed != set(generators.values()):
        raise InvalidMappingError("Dynamic target generators cannot be expressed as YARRRML targets")
    return descriptions, consumed
