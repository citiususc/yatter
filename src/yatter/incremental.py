"""Expand IncRML operations and compile the metadata for LDES logical targets."""

from rdflib import Literal, Namespace, RDF

from . import constants as c
from .errors import InvalidMappingError
from .standard_document import absolute_iri, keys, mapping, sequence
from .standard_terms import object_specs, term_spec

IDLAB = Namespace("https://w3id.org/imec/idlab/function#")
RMLT = Namespace("http://semweb.mmlab.be/ns/rml-target#")
LDES = Namespace("https://w3id.org/ldes#")
TREE = Namespace("https://w3id.org/tree#")
MODIFIABLE = (c.YARRRML_SOURCES, c.YARRRML_SUBJECTS, c.YARRRML_GRAPHS, c.YARRRML_PREDICATEOBJECT)
LDES_PATHS = {
    "timestampPath": (LDES.timestampPath, "http://purl.org/dc/terms/created"),
    "versionOfPath": (LDES.versionOfPath, "http://purl.org/dc/terms/isVersionOf"),
    "shape": (TREE.shape, None),
}


def expand_incremental(document, spec, sources, combination):
    """Yield the ordinary YARRRML mapping associated with each change operation."""
    operations = mapping(spec["changeDetection"], "Change detection")
    for action, description in operations.items():
        if action not in {"create", "update", "delete"}:
            raise InvalidMappingError(f"Unknown change detection operation: {action!r}")
        operation = mapping(description if description is not None else {}, "Change operation")
        explicit = operation.get("explicit", True)
        if not isinstance(explicit, bool):
            raise InvalidMappingError("A change operation's explicit key must be a boolean")
        name = f"{'explicit' if explicit else 'implicit'}{action.capitalize()}"
        mapping_spec = {key: value for key, value in spec.items() if key != "changeDetection"}
        additions = modification(operation, "mappingAdd")
        removals = modification(operation, "mappingRemove")
        if action == "delete":
            kept = []
            if c.YARRRML_PREDICATEOBJECT not in additions:
                for value in sequence(mapping_spec.get(c.YARRRML_PREDICATEOBJECT, [])):
                    pair = combination(value)
                    predicates = [p for p in sequence(pair.get(c.YARRRML_PREDICATES, []))
                                  if term_spec(p).get(c.YARRRML_VALUE) == "a"
                                  or document.expand(str(term_spec(p).get(c.YARRRML_VALUE))) == str(RDF.type)]
                    if predicates:
                        kept.append({**pair, c.YARRRML_PREDICATES: predicates})
            mapping_spec[c.YARRRML_PREDICATEOBJECT] = kept
        apply_modifications(mapping_spec, additions, removals, sources, combination)

        watched = operation.get("watchedProperties")
        watched_template = None
        if watched is not None and name == "implicitUpdate":
            references = []
            for item in sequence(watched):
                if not isinstance(item, str):
                    raise InvalidMappingError("A watched property must be a reference")
                prop, field = document.expression(item)
                if prop != c.RML.reference:
                    raise InvalidMappingError("A watched property must be a reference")
                references.append(f"{field}={item}")
            watched_template = "&".join(references)

        subjects = []
        for term in sequence(mapping_spec.get(c.YARRRML_SUBJECTS, [])):
            subject = term_spec(term)
            targets = subject.pop(c.YARRRML_TARGETS, None)
            subject_type = subject.get(c.YARRRML_TYPE, "iri")
            if subject_type not in {"iri", "uri", "unsafeiri", "unsafeuri"}:
                raise InvalidMappingError("Change detection requires IRI subjects")
            params = [[str(IDLAB.iri), {**subject, c.YARRRML_TYPE: subject_type}]]
            if watched_template is not None:
                params.append([str(IDLAB.watchedProperty), watched_template])
            replacement = {c.YARRRML_FUNCTION: str(IDLAB[name]), c.YARRRML_PARAMETERS: params, c.YARRRML_TYPE: "iri"}
            if targets is not None:
                replacement[c.YARRRML_TARGETS] = targets
            subjects.append(replacement)
        if not subjects:
            raise InvalidMappingError("A change operation requires a subject")
        mapping_spec[c.YARRRML_SUBJECTS] = subjects
        yield action, mapping_spec


def modification(operation, key):
    return keys(mapping(operation.get(key, {}), key), *MODIFIABLE, allowed=())


def apply_modifications(spec, additions, removals, sources, combination):
    for key in MODIFIABLE:
        if key not in additions and key not in removals:
            continue
        value = spec.get(key, [])
        values = sources.entries(value) if key == c.YARRRML_SOURCES else sequence(value)
        if key in removals:
            remove = removals[key]
            if remove is None or remove == []:
                values = []
            elif key == c.YARRRML_PREDICATEOBJECT:
                remove_pairs = [combination(item) for item in sequence(remove)]
                remaining = []
                for item in values:
                    pair = combination(item)
                    predicates = sequence(pair.get(c.YARRRML_PREDICATES, []))
                    objects = object_specs(pair.get(c.YARRRML_OBJECTS, []))
                    for predicate in predicates:
                        kept = [
                            obj for obj in objects if not any(
                                term_spec(predicate) in map(term_spec, sequence(rule.get(c.YARRRML_PREDICATES, [])))
                                and obj in object_specs(rule.get(c.YARRRML_OBJECTS, []))
                                for rule in remove_pairs
                            )
                        ]
                        if kept:
                            remaining.append({**pair, c.YARRRML_PREDICATES: predicate, c.YARRRML_OBJECTS: kept})
                values = remaining
            else:
                for item in sequence(remove):
                    values = remove_description(key, values, item, sources)
        add = additions.get(key, [])
        for item in sources.entries(add) if key == c.YARRRML_SOURCES else sequence(add):
            if key == c.YARRRML_SUBJECTS and isinstance(item, dict):
                item = term_spec(item)
            identity = c.YARRRML_ACCESS if key == c.YARRRML_SOURCES else c.YARRRML_VALUE
            if (key in {c.YARRRML_SOURCES, c.YARRRML_SUBJECTS} and isinstance(item, dict)
                    and identity not in item and c.YARRRML_FUNCTION not in item):
                values = [{**as_description(key, value, sources), **item} for value in values]
            else:
                values = [*values, item]
        spec[key] = values


def as_description(key, value, sources):
    if key == c.YARRRML_SOURCES:
        definition = sources.definitions[value] if isinstance(value, str) and value in sources.definitions else value
        return sources.describe(definition)
    return term_spec(value)


def remove_description(key, values, item, sources):
    if key == c.YARRRML_SOURCES and isinstance(item, str) and item not in sources.definitions:
        result = []
        for value in values:
            if value != item:
                try:
                    spec = as_description(key, value, sources)
                except InvalidMappingError:
                    result.append(value)
                    continue
                result.append({k: v for k, v in spec.items() if k != item} if item in spec else value)
        return result
    if key == c.YARRRML_SUBJECTS and isinstance(item, dict):
        target = keys(item, c.YARRRML_TARGETS)
        if set(target) == {c.YARRRML_TARGETS}:
            return [{k: v for k, v in term_spec(value).items() if k != c.YARRRML_TARGETS} for value in values]
    if key == c.YARRRML_SUBJECTS:
        return [value for value in values if term_spec(value) != term_spec(item)]
    return [value for value in values if value != item]


def write_ldes(document, owner, description):
    spec = mapping(description, "LDES target")

    def iri(value):
        if not isinstance(value, str):
            raise InvalidMappingError("LDES target metadata requires an IRI")
        return absolute_iri(document.expand(value), "LDES target metadata")

    owner.types(RMLT.EventStreamTarget)
    owner.property(RMLT.ldesBaseIRI, iri(spec.get("id")))
    immutable = spec.get("generateImmutableIRI", False)
    if not isinstance(immutable, bool):
        raise InvalidMappingError("generateImmutableIRI must be a boolean")
    if immutable:
        owner.property(RMLT.ldesGenerateImmutableIRI, Literal(True))
    with owner.nested(RMLT.ldes, LDES.EventStream) as stream:
        for key, (prop, default) in LDES_PATHS.items():
            value = spec.get(key, default)
            if value is not None:
                stream.property(prop, iri(value))


def read_ldes(graph, target):
    base = graph.value(target, RMLT.ldesBaseIRI)
    if base is None:
        return None
    description = {"id": str(base)}
    immutable = graph.value(target, RMLT.ldesGenerateImmutableIRI)
    if immutable is not None:
        description["generateImmutableIRI"] = immutable.toPython()
    stream = graph.value(target, RMLT.ldes)
    if stream is not None:
        for key, (prop, _) in LDES_PATHS.items():
            value = graph.value(stream, prop)
            if value is not None:
                description[key] = str(value)
    return description
