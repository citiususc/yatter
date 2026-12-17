"""Read current RML expressions as YARRRML, including existing Core mappings."""

import re
from itertools import chain
from urllib.parse import unquote

from rdflib import BNode, Literal, Namespace, RDF, RDFS, URIRef
from rdflib.collection import Collection

from .. import constants as c
from ..errors import InvalidMappingError
from .dynamic_targets import read_dynamic_targets
from .http_request import RMLE, read_authentications, read_request
from .incremental import read_ldes
from .source_reader import get_core_logical_source, read_source_options
from .document import REFERENCE, RML
from .logical_sources import HCTL, SECURITY, TD
from .access import FORMATS, SD

DCTERMS = Namespace(c.DCTERMS_NAMESPACE)
FOAF = Namespace(c.FOAF_NAMESPACE)
VOID = Namespace(c.VOID_NAMESPACE)
TERM_TYPES = {RML[local]: key for key, local in c.YARRRML_TERM_TYPES.items()}
COLLECTIONS = {RDF[kind.capitalize()]: kind for kind in c.YARRRML_GATHER_AS_OPTIONS}
TEMPLATE_PART = re.compile(r"\\([{}\\])|\{((?:\\.|[^{}\\])*)\}")
TEMPLATE_ESCAPE = re.compile(r"\\([{}\\])")


def _single(graph, node, predicate, required=False):
    values = list(graph.objects(node, predicate))
    if len(values) > 1 or (required and not values):
        raise InvalidMappingError(f"Expected {'exactly' if required else 'at most'} one {predicate}")
    return values[0] if values else None


def name(iri):
    if not isinstance(iri, URIRef):
        raise InvalidMappingError("A named RML rule must have an IRI")
    return unquote(str(iri).rsplit("#", 1)[-1].rsplit("/", 1)[-1])


def reference(text):
    return "$(" + re.sub(r"[()\\]", lambda match: "\\" + match[0], text) + ")"


def literal_text(text):
    if "$(" in text:
        raise InvalidMappingError("A constant containing YARRRML reference syntax cannot be represented")
    return text.replace(":", r"\:", 1)


def escape_template_prefix(text):
    head, reference_start, rest = text.partition("$(")
    if ":" in head and not head.partition(":")[2].startswith("//"):
        head = head.replace(":", r"\:", 1)
    return head + reference_start + rest


def expression(prop, value):
    if prop == RML.reference:
        return reference(str(value))
    if prop == RML.template:
        text = str(value)
        parts, start = [], 0
        for match in TEMPLATE_PART.finditer(text):
            parts.append(text[start:match.start()])
            if match[2] is not None:
                parts.append(reference(TEMPLATE_ESCAPE.sub(r"\1", match[2])))
            else:
                parts.append(match[1])
            start = match.end()
        parts.append(text[start:])
        return escape_template_prefix("".join(parts))
    if isinstance(value, Literal):
        return literal_text(str(value))
    return str(value)


class InverseTranslation:
    def __init__(self, graph):
        self.graph = graph
        self.sources = {}
        self.targets = {}
        self.dynamic_targets = {}
        self.source_order = {}

    def translate(self):
        graph = self.graph
        # A triples map can omit the logical source for a static mapping.
        nodes = set(graph.subjects(RML.subjectMap)) | set(graph.subjects(RML.subject))
        source_nodes = named_nodes(chain(
            graph.subjects(RDF.type, RML.LogicalSource),
            graph.subjects(RDF.type, RML.LogicalView),
            graph.subjects(RML.source),
            graph.subjects(RML.viewOn),
        ))
        target_nodes = named_nodes(chain(
            graph.subjects(RDF.type, RML.LogicalTarget),
            graph.subjects(RML.target),
        ))
        authentication_nodes = named_nodes(graph.subjects(RDF.type, RMLE.CssClientCredentialsAuthentication))
        authors = self.authors()
        rule_nodes = nodes or (*source_nodes, *target_nodes, *authentication_nodes)
        if not rule_nodes and not authors and len(graph):
            raise InvalidMappingError("No RML triples maps with subjects or logical sources found; check the selected profile")
        result = {
            c.YARRRML_PREFIXES: {prefix: str(uri) for prefix, uri in graph.namespaces() if prefix},
            c.YARRRML_MAPPINGS: {},
        }
        bases = {str(node).rsplit("#", 1)[0] for node in rule_nodes}
        if len(bases) == 1 and all("#" in node for node in rule_nodes):
            base = bases.pop()
            if base:
                result[c.YARRRML_RULE_BASE] = base
        mappings = result[c.YARRRML_MAPPINGS]
        self.dynamic_targets, generators = read_dynamic_targets(
            graph, nodes, name, self.dynamic_expression, self.source
        )
        self.targets.update(self.dynamic_targets)
        order = {
            rule: self.wot_index(next((source for source in graph.objects(rule, RML.logicalSource)
                                       if isinstance(source, BNode)), None))
            for rule in nodes - generators
        }
        for triples_map in sorted(order, key=lambda rule: (order[rule], rule)):
            key = name(triples_map)
            if key in mappings:
                raise InvalidMappingError(f"Triples maps have the same YARRRML identifier: {key}")
            mappings[key] = self.triples_map(triples_map)
        for source in source_nodes:
            self.source(source)
        for target in target_nodes:
            self.target(target)
        if self.sources:
            result[c.YARRRML_SOURCES] = dict(sorted(
                self.sources.items(), key=lambda entry: self.source_order.get(entry[0], float("inf"))
            ))
            if self.source_order and min(self.source_order.values()) < min(order.values(), default=float("inf")):
                # WoT identifiers are numbered in document order, including inline sources.
                result = {c.YARRRML_SOURCES: result[c.YARRRML_SOURCES], **result}
        if self.targets:
            result[c.YARRRML_TARGETS] = self.targets
        if authors:
            result[c.YARRRML_AUTHORS] = authors
        authentications = read_authentications(graph, name)
        if authentications:
            result["authentications"] = authentications
        return result

    def triples_map(self, node):
        graph = self.graph
        result = {}
        bases = _single(graph, node, RML.baseIRI)
        if bases is not None:
            result[c.YARRRML_BASE] = str(bases)
        sources = list(graph.objects(node, RML.logicalSource))
        if sources:
            result[c.YARRRML_SOURCES] = [self.source(source) for source in sources]
        subjects = self.terms(node, "subject")
        if len(subjects) != 1:
            raise InvalidMappingError("A mapping must define exactly one subject map")
        subject = subjects[0]
        if c.YARRRML_CONDITIONS in subject:
            result[c.YARRRML_CONDITIONS] = subject.pop(c.YARRRML_CONDITIONS)
        result[c.YARRRML_SUBJECT_SHORT] = subject
        subject_map = graph.value(node, RML.subjectMap)
        poms = []
        if subject_map is not None:
            graphs = self.terms(subject_map, "graph")
            if graphs:
                result[c.YARRRML_GRAPHS] = graphs
            for value in graph.objects(subject_map, RML["class"]):
                poms.append(["a", str(value)])
        for pom in graph.objects(node, RML.predicateObjectMap):
            predicates = self.terms(pom, "predicate")
            objects = self.terms(pom, "object")
            if not predicates or not objects:
                raise InvalidMappingError("A predicate-object map requires predicates and objects")
            groups = []
            for predicate in predicates:
                conditions = predicate.pop(c.YARRRML_CONDITIONS, [])
                for group_conditions, group in groups:
                    if group_conditions == conditions:
                        group.append(predicate)
                        break
                else:
                    groups.append((conditions, [predicate]))
            for conditions, group in groups:
                item = {c.YARRRML_PREDICATE_SHORT: group, c.YARRRML_OBJECT_SHORT: objects}
                if conditions:
                    item[c.YARRRML_CONDITIONS] = conditions
                graphs = self.terms(pom, "graph")
                if graphs:
                    item[c.YARRRML_GRAPHS] = graphs
                poms.append(item)
        if poms:
            result[c.YARRRML_PREDICATEOBJECT_SHORT] = poms
        return result

    def source(self, node):
        if isinstance(node, URIRef):
            self.source_order[name(node)] = self.wot_index(node)
        if (node, RDF.type, RML.LogicalView) in self.graph or (node, RML.viewOn, None) in self.graph:
            return self.view(node)
        if isinstance(node, URIRef):
            key = name(node)
            if key not in self.sources:
                self.sources[key] = self.source_spec(node)
            return key
        return self.source_spec(node)

    def wot_index(self, node):
        graph = self.graph
        if node is not None:
            parent = graph.value(node, RML.viewOn)
            if isinstance(parent, BNode):
                node = parent
            affordance = graph.value(node, RML.source)
            if isinstance(affordance, URIRef):
                index = name(affordance).removeprefix("propertyAffordance_")
                if index.isascii() and index.isdecimal():
                    return int(index)
        return float("inf")

    def source_spec(self, node):
        endpoint = self.graph.value(node, RML.source)
        if endpoint is not None:
            request = read_request(self.graph, endpoint, name)
            if request is not None:
                request.update(read_source_options(self.graph, endpoint, RML))
                self.source_iterator(node, request)
                return request
        if endpoint is not None and (endpoint, RDF.type, TD.PropertyAffordance) in self.graph:
            return self.wot(node, endpoint)
        if endpoint is not None and (endpoint, RDF.type, SD.Service) in self.graph:
            spec = {c.YARRRML_TYPE: "sparql", c.YARRRML_ACCESS: str(self.graph.value(endpoint, SD.endpoint))}
            for key, value in read_source_options(self.graph, endpoint, RML).items():
                spec[key] = value
            self.source_iterator(node, spec)
            return spec
        return get_core_logical_source(node, self.graph)

    def wot(self, source, affordance):
        graph = self.graph
        form = _single(graph, affordance, TD.hasForm, required=True)
        access = _single(graph, form, HCTL.hasTarget, required=True)
        result = {c.YARRRML_ACCESS: str(access), c.YARRRML_TYPE: "wot"}
        content_type = graph.value(form, HCTL.forContentType)
        if content_type is not None:
            result[c.YARRRML_CONTENT_TYPE] = str(content_type)
        operation = graph.value(form, HCTL.hasOperationType)
        if operation is not None:
            result[c.YARRRML_OPERATION_TYPE] = "write" if operation == TD.writeproperty else "read"
        thing = next(graph.subjects(TD.hasPropertyAffordance, affordance), None)
        if thing is not None:
            schemes = []
            for node in graph.objects(thing, TD.hasSecurityConfiguration):
                kind = graph.value(node, RDF.type)
                if kind not in {SECURITY.NoSecurityScheme, SECURITY.APISecurityScheme}:
                    raise InvalidMappingError(f"Unknown WoT security scheme: {kind}")
                scheme = {c.YARRRML_TYPE: "none" if kind == SECURITY.NoSecurityScheme else "apikey"}
                for key in ("in", "name", "value"):
                    value = graph.value(node, SECURITY[key])
                    if value is not None:
                        scheme[key] = str(value)
                schemes.append(scheme)
            result[c.YARRRML_SECURITY] = schemes
        self.source_iterator(source, result)
        return result

    def authors(self):
        graph = self.graph
        result = []
        for dataset in graph.subjects(RDF.type, VOID.Dataset):
            for author in graph.objects(dataset, DCTERMS.contributor):
                if isinstance(author, URIRef):
                    result.append(str(author))
                else:
                    person = {}
                    for key, prop in (("name", RDFS.label), ("email", FOAF.mbox), ("website", FOAF.homepage)):
                        value = graph.value(author, prop)
                        if value is not None:
                            person[key] = str(value).removeprefix("mailto:") if key == "email" else str(value)
                    result.append(person)
        return result

    def source_iterator(self, node, spec):
        formulation = self.graph.value(node, RML.referenceFormulation)
        if formulation is not None:
            spec[c.YARRRML_REFERENCE_FORMULATION] = (
                "sparqlcsv" if str(formulation) == c.FORMATS_NAMESPACE + "SPARQL_Results_CSV"
                else str(formulation).removeprefix(c.RML_NAMESPACE).lower()
            )
        iterator = self.graph.value(node, RML.iterator)
        if iterator is not None:
            spec[c.YARRRML_ITERATOR] = str(iterator)

    def view(self, node, name_required=False):
        if not isinstance(node, URIRef) and name_required:
            raise InvalidMappingError("A joined or annotated logical view requires a name")
        key = name(node) if isinstance(node, URIRef) else None
        if key in self.sources:
            return key
        spec = {}
        if key is not None:
            self.sources[key] = spec
        graph = self.graph
        spec[c.YARRRML_VIEW_ON] = self.source(_single(graph, node, RML.viewOn, required=True))
        spec[c.YARRRML_FIELDS] = self.fields(node)
        for join_type in (c.YARRRML_INNER_JOIN, c.YARRRML_LEFT_JOIN):
            joins = []
            for join in graph.objects(node, RML[join_type]):
                parent = _single(graph, join, RML.parentLogicalView, required=True)
                entry = {c.YARRRML_PARENT: self.view(parent, name_required=True),
                         c.YARRRML_FIELDS: self.fields(join)}
                conditions = self.joins(join)
                if conditions:
                    entry[c.YARRRML_CONDITIONS] = conditions
                joins.append(entry)
            if joins:
                spec[join_type] = joins
        annotations = []
        kinds = {RML[local]: key for key, local in c.STANDARD_ANNOTATIONS.items()}
        for annotation in graph.objects(node, RML.structuralAnnotation):
            kind = kinds.get(graph.value(annotation, RDF.type))
            if kind is None:
                raise InvalidMappingError("Unknown structural annotation")
            field_list = _single(graph, annotation, RML.onFields, required=True)
            entry = {kind: [str(value) for value in Collection(graph, field_list)]}
            target = graph.value(annotation, RML.targetView)
            if target is not None:
                entry[c.YARRRML_TARGET_VIEW] = self.view(target, name_required=True)
                target_fields = _single(graph, annotation, RML.targetFields, required=True)
                entry[c.YARRRML_TARGET_FIELDS] = [str(value) for value in Collection(graph, target_fields)]
            annotations.append(entry)
        if annotations:
            spec[c.YARRRML_ANNOTATIONS] = annotations
        return key if key is not None else spec

    def fields(self, node):
        entries = {}
        for field in self.graph.objects(node, RML.field):
            key = str(_single(self.graph, field, RML.fieldName, required=True))
            entry = self.term(field, "field")
            children = self.fields(field)
            if children:
                entry[c.YARRRML_FIELDS] = children
            self.source_iterator(field, entry)
            entries[key] = entry
        return entries

    def terms(self, owner, position):
        terms = [self.constant(value, position) for value in self.graph.objects(owner, RML[position])]
        terms.extend(self.term(node, position) for node in self.graph.objects(owner, RML[position + "Map"]))
        return terms

    def constant(self, value, position):
        if isinstance(value, URIRef):
            result = {c.YARRRML_VALUE: str(value)}
            if position in {"object", "inputValue", "member"}:
                result[c.YARRRML_TYPE] = "iri"
            return result
        if not isinstance(value, Literal):
            raise InvalidMappingError("A constant expression requires an IRI or literal")
        result = {c.YARRRML_VALUE: literal_text(str(value))}
        if position == "object":
            result[c.YARRRML_TYPE] = "literal"
        if value.language:
            result[c.YARRRML_LANGUAGE] = value.language
        if value.datatype:
            result[c.YARRRML_DATATYPE] = str(value.datatype)
        return result

    def term(self, node, position):
        graph = self.graph
        parent = graph.value(node, RML.parentTriplesMap)
        if parent is not None:
            result = {c.YARRRML_MAPPING: name(parent)}
            conditions = self.joins(node)
            if conditions:
                result[c.YARRRML_CONDITIONS] = conditions
            return result

        result = {}
        execution = _single(graph, node, RML.functionExecution)
        if execution is not None:
            result.update(self.function(node, execution))
        else:
            for prop in (RML.constant, RML.reference, RML.template):
                value = _single(graph, node, prop)
                if value is not None:
                    if prop == RML.constant:
                        result.update(self.constant(value, position))
                    else:
                        result[c.YARRRML_VALUE] = expression(prop, value)
                        if prop == RML.template and position in {"object", "member", "inputValue"}:
                            result[c.YARRRML_TYPE] = "iri"
        term_type = _single(graph, node, RML.termType)
        if term_type is not None:
            if term_type not in TERM_TYPES:
                raise InvalidMappingError(f"Unknown RML term type: {term_type}")
            result[c.YARRRML_TYPE] = TERM_TYPES[term_type]
        for key in (c.YARRRML_DATATYPE, c.YARRRML_LANGUAGE):
            value = self.terms(node, key)
            if len(value) > 1:
                raise InvalidMappingError(f"Multiple {key} maps cannot be represented")
            if value:
                result[key] = value[0]
                if result.get(c.YARRRML_TYPE) == "iri":
                    result[c.YARRRML_TYPE] = "literal"
        conditions = [self.function(condition, _single(graph, condition, RML.functionExecution, required=True))
                      for condition in graph.objects(node, RML.condition)]
        if conditions:
            result[c.YARRRML_CONDITIONS] = conditions
        targets = [self.target(target) for target in graph.objects(node, RML.logicalTarget)]
        for target in graph.objects(node, RMLE.logicalTargetMap):
            value = self.dynamic_expression(target)
            if not REFERENCE.search(value):
                value = next((name for name, spec in self.dynamic_targets.items() if spec["id"] == value), value)
            targets.append(value)
        if targets:
            result[c.YARRRML_TARGETS] = targets
        head = _single(graph, node, RML.gather)
        if head is not None:
            kind = graph.value(node, RML.gatherAs)
            if kind is not None:
                if kind not in COLLECTIONS:
                    raise InvalidMappingError(f"Unknown RML collection type: {kind}")
                result[c.YARRRML_GATHER_AS] = COLLECTIONS[kind]
            result[c.YARRRML_GATHER] = [self.term(member, "member") for member in Collection(graph, head)]
            strategy = graph.value(node, RML.strategy)
            if strategy is not None:
                result[c.YARRRML_STRATEGY] = str(strategy).removeprefix(c.RML_NAMESPACE)
            empty = graph.value(node, RML.allowEmptyListAndContainer)
            if empty is not None:
                result[c.YARRRML_EMPTY] = empty.toPython()
        return result

    def dynamic_expression(self, node):
        for prop in (RML.constant, RML.reference, RML.template):
            value = self.graph.value(node, prop)
            if value is not None:
                if prop == RML.constant:
                    return str(value)
                return expression(prop, value)
        raise InvalidMappingError("A logical target map requires an expression")

    def joins(self, node):
        values = []
        for join in self.graph.objects(node, RML.joinCondition):
            pair = []
            for side in ("child", "parent"):
                shortcut = self.graph.value(join, RML[side])
                if shortcut is not None:
                    pair.append(reference(str(shortcut)))
                else:
                    operand = _single(self.graph, join, RML[side + "Map"], required=True)
                    pair.append(self.term(operand, side)[c.YARRRML_VALUE])
            values.append(pair)
        return values

    def function(self, owner, execution):
        graph = self.graph
        name = self.expression_iri(execution, "function", required=True)
        result = {c.YARRRML_FUNCTION: str(name)}
        output = self.expression_iri(owner, "return") or self.expression_iri(execution, "return")
        if output is not None:
            result[c.YARRRML_RETURN] = str(output)
        params = []
        for input_node in graph.objects(execution, RML.input):
            parameter = self.expression_iri(input_node, "parameter", required=True)
            values = self.terms(input_node, "inputValue")
            if len(values) != 1:
                raise InvalidMappingError("An input requires one value")
            params.append([str(parameter), values[0]])
        if params:
            result[c.YARRRML_PARAMETERS] = params
        return result

    def expression_iri(self, node, key, required=False):
        value = _single(self.graph, node, RML[key])
        expression_map = _single(self.graph, node, RML[key + "Map"])
        if expression_map is not None:
            value = _single(self.graph, expression_map, RML.constant, required=True)
        if (required or value is not None) and not isinstance(value, URIRef):
            raise InvalidMappingError(f"Expected a constant {key} IRI")
        return value

    def target(self, node):
        if isinstance(node, URIRef):
            key = name(node)
            if key not in self.targets:
                self.targets[key] = self.target_spec(node)
            return key
        return self.target_spec(node)

    def target_spec(self, node):
        graph = self.graph
        target = _single(graph, node, RML.target, required=True)
        result = read_source_options(graph, target, RML)
        request = read_request(graph, target, name)
        path = graph.value(target, RML.path)
        endpoint = graph.value(target, SD.endpoint)
        if request is not None:
            result.update(request)
        elif path is not None:
            result[c.YARRRML_ACCESS] = str(path)
        elif endpoint is not None:
            result.update({c.YARRRML_ACCESS: str(endpoint), c.YARRRML_TYPE: "sparql"})
        else:
            for namespace, kind in ((c.VOID_NAMESPACE, "void"), (c.DCAT_NAMESPACE, "dcat")):
                access = graph.value(target, Namespace(namespace).dataDump)
                if access is not None:
                    result.update({c.YARRRML_ACCESS: str(access), c.YARRRML_TYPE: kind})
                    break
            else:
                raise InvalidMappingError("Unsupported logical target destination")
        serialization = graph.value(node, RML.serialization)
        if serialization is not None:
            names = {FORMATS[local]: name for name, local in c.STANDARD_OUTPUT_FORMATS.items()}
            if serialization not in names:
                raise InvalidMappingError(f"Unknown serialization: {serialization}")
            result[c.YARRRML_SERIALIZATION] = names[serialization]
        mode = graph.value(target, RML.mode)
        if mode is not None:
            result[c.YARRRML_MODE] = str(mode).removeprefix(c.RML_NAMESPACE).lower()
        ldes = read_ldes(graph, node)
        if ldes is not None:
            result["ldes"] = ldes
        return result


def named_nodes(nodes):
    return tuple(dict.fromkeys(node for node in nodes if isinstance(node, URIRef)))


def translate_to_yarrrml(graph):
    return InverseTranslation(graph).translate()
