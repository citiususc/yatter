"""Expression maps, functions, conditions and collection members."""

import math
from decimal import Decimal

from rdflib import Literal, RDF, XSD

from . import constants as c
from .errors import InvalidMappingError
from .standard_document import ABSOLUTE_IRI, RML, RML_FN, iri, keys, mapping, sequence

TERM_KEYS = (c.YARRRML_VALUE, c.YARRRML_FUNCTION, c.YARRRML_PARAMETERS,
             c.YARRRML_CONDITIONS, c.YARRRML_TARGETS)
COLLECTION_POSITIONS = {"subject", "object", "member"}
LITERAL_POSITIONS = {"object", "member", "inputValue", "language", "field"}
IRI_POSITIONS = {"predicate", "datatype", "function", "parameter", "return"}


def numeric_literal(value):
    """Apply the YAML-to-RDF lexical and datatype rules to scalar values."""
    if isinstance(value, bool):
        return ("true" if value else "false"), XSD.boolean
    lexical = getattr(value, "yaml_lexical", str(value))
    if isinstance(value, int):
        return lexical, XSD.integer
    if isinstance(value, (float, Decimal)):
        if math.isnan(value):
            lexical = "NaN"
        elif math.isinf(value):
            lexical = "INF" if value > 0 else "-INF"
        return lexical, XSD.double
    return lexical, None


def term_spec(value):
    if isinstance(value, dict):
        term = keys(value, *TERM_KEYS)
        nested = term.get(c.YARRRML_VALUE)
        if isinstance(nested, dict):
            del term[c.YARRRML_VALUE]
            term = {**keys(nested, *TERM_KEYS), **term}
        return term
    if isinstance(value, str):
        expression, separator, suffix = value.rpartition("~")
        if separator and suffix in c.YARRRML_TERM_TYPES:
            return {c.YARRRML_VALUE: expression or None, c.YARRRML_TYPE: suffix}
    return {c.YARRRML_VALUE: value}


def modified_object(value, modifier):
    spec = term_spec(value)
    if isinstance(modifier, str) and modifier.endswith(c.YARRRML_LANG):
        spec.setdefault(c.YARRRML_LANGUAGE, modifier[:-len(c.YARRRML_LANG)])
    else:
        spec.setdefault(c.YARRRML_DATATYPE, modifier)
    return spec


def object_specs(value):
    return [modified_object(*item) if isinstance(item, list) and len(item) == 2 else term_spec(item)
            for item in sequence(value)]


def expression_pair(value, description):
    if not isinstance(value, list) or len(value) != 2 or any(
        item is None or isinstance(item, (list, dict)) for item in value
    ):
        raise InvalidMappingError(f"{description} must be a pair of expressions")
    return value


def pairs(value, description):
    if value is None:
        return []
    if isinstance(value, list) and value and isinstance(value[0], list):
        return [expression_pair(pair, description) for pair in value]
    return [expression_pair(value, description)]


def condition_specs(value):
    if value is None:
        return []
    if isinstance(value, list) and value and not isinstance(value[0], (dict, list)):
        return [value]
    return sequence(value)


class Terms:
    def __init__(self, document, targets, resolve_mappings):
        self.document = document
        self.targets = targets
        self.resolve_mappings = resolve_mappings

    def expression(self, node, value, as_iri=False, datatype=None, language=None, as_template=False):
        lexical, scalar_datatype = numeric_literal(value)
        prop, text = self.document.expression(lexical)
        if prop == RML.constant and as_template:
            prop = RML.template
            text = self.document.escape_template(text)
        if prop == RML.constant and as_iri:
            rdf_value = iri(text, "constant")
        elif prop == RML.constant:
            rdf_value = Literal(text, lang=language, datatype=None if language else datatype or scalar_datatype,
                                normalize=False)
        else:
            rdf_value = Literal(text)
        node.property(prop, rdf_value)
        return prop

    def term(self, node, spec, position, default_type=None):
        value = spec.get(c.YARRRML_VALUE)
        if c.YARRRML_QUOTED in spec or c.YARRRML_NON_ASSERTED in spec:
            raise InvalidMappingError("RML-Star is not supported by the RML profile")

        collection = self.collection(node, spec, position)
        function = c.YARRRML_FUNCTION in spec
        if function:
            self.function(node, spec)

        explicit_type = spec.get(c.YARRRML_TYPE)
        if default_type is None:
            default_type = "literal" if position in LITERAL_POSITIONS else "iri"
        if collection:
            default_type = "blank" if value is None and not function else "iri"
        elif value is None and not function and position in {"subject", "graph"}:
            default_type = "blank"
        if isinstance(value, (bool, int, float, Decimal)) and position in {"object", "member", "inputValue"}:
            default_type = "literal"
        term_type = explicit_type or default_type
        if not isinstance(term_type, str) or term_type not in c.YARRRML_TERM_TYPES:
            raise InvalidMappingError(f"Unknown term type: {term_type!r}")
        if (position in IRI_POSITIONS and term_type in {"literal", "blank"}
                or position in {"subject", "graph"} and term_type == "literal"):
            raise InvalidMappingError(f"The term type {term_type!r} is not valid for {position}")

        datatype = spec.get(c.YARRRML_DATATYPE)
        language = spec.get(c.YARRRML_LANGUAGE)
        if datatype is not None or language is not None:
            if explicit_type not in (None, "literal"):
                raise InvalidMappingError("Datatypes and languages require a literal term")
            term_type = "literal"
        datatype_iri = self.annotation_constant(datatype, as_iri=True)
        language_tag = self.annotation_constant(language)
        if datatype is not None and language is not None and datatype_iri != RDF.langString:
            raise InvalidMappingError("A language-tagged literal has datatype rdf:langString")
        preserve_metadata = (
            datatype is not None and datatype_iri is None
            or language is not None and language_tag is None
        )
        prop = None
        if value is not None and not function:
            try:
                prop = self.expression(node, value, term_type not in {"literal", "blank"},
                                       datatype_iri, language_tag, preserve_metadata)
            except ValueError as exc:
                raise InvalidMappingError(str(exc)) from exc
            if prop == RML.constant and term_type == "blank":
                raise InvalidMappingError("A blank node with a value requires a reference or function")
        if prop is None and not (function or collection) and term_type != "blank":
            raise InvalidMappingError(f"A {position} term requires a value")

        # RML infers literal references and IRI templates. Function outputs and
        # types that differ from the RML default require their own term type.
        if prop != RML.constant and (
            (explicit_type and not (position == "member" and prop == RML.template and term_type == "iri"))
            or term_type == "blank" and not collection
            or prop == RML.template and term_type == "literal" and position != "field"
            or prop == RML.reference and position in LITERAL_POSITIONS and term_type != "literal"
        ):
            node.property(RML.termType, RML[c.YARRRML_TERM_TYPES[term_type]])

        if prop != RML.constant:
            if datatype is not None and (datatype_iri != RDF.langString or language is None):
                with node.nested(RML.datatypeMap) as datatype_map:
                    self.term(datatype_map, term_spec(datatype), "datatype")
            if language is not None:
                with node.nested(RML.languageMap) as language_map:
                    self.term(language_map, term_spec(language), "language")

        self.conditions(node, spec.get(c.YARRRML_CONDITIONS))
        self.targets.attach(node, spec.get(c.YARRRML_TARGETS))
        return node

    def annotation_constant(self, value, as_iri=False):
        if isinstance(value, str):
            prop, text = self.document.expression(value)
            if prop == RML.constant:
                return iri(text, "datatype") if as_iri else text
        return None

    def collection(self, node, spec, position):
        kind = spec.get(c.YARRRML_GATHER_AS)
        members = spec.get(c.YARRRML_GATHER)
        for shortcut in c.YARRRML_GATHER_AS_OPTIONS:
            if shortcut in spec:
                kind, members = shortcut, spec[shortcut]
        if members is None:
            return False
        if position not in COLLECTION_POSITIONS:
            raise InvalidMappingError(f"Collections are not allowed in {position} maps")
        if kind is not None and kind not in c.YARRRML_GATHER_AS_OPTIONS:
            raise InvalidMappingError(f"Invalid gatherAs: {kind!r}")
        if kind is not None:
            node.property(RML.gatherAs, RDF[kind.capitalize()])
        if c.YARRRML_EMPTY in spec:
            value = spec[c.YARRRML_EMPTY]
            if not isinstance(value, bool):
                raise InvalidMappingError("empty must be true or false")
            node.property(RML.allowEmptyListAndContainer, Literal(value))
        if c.YARRRML_STRATEGY in spec:
            strategy = spec[c.YARRRML_STRATEGY]
            if strategy not in c.YARRRML_STRATEGY_OPTIONS:
                raise InvalidMappingError(f"Invalid collection strategy: {strategy!r}")
            node.property(RML.strategy, RML[strategy])
        node.collection(RML.gather, [
            node for member in object_specs(members) for node in self.member_maps(member)
        ])
        return True

    def member_maps(self, spec):
        if c.YARRRML_MAPPING not in spec:
            return [self.term(self.document.turtle.block(), spec, "member")]
        conditions = pairs(spec.get(c.YARRRML_CONDITIONS), "A member join condition")
        result = []
        for rule in self.resolve_mappings(spec[c.YARRRML_MAPPING]):
            node = self.document.turtle.block()
            node.property(RML.parentTriplesMap, rule.node)
            self.joins(node, conditions)
            result.append(node)
        return result

    def function_name(self, value):
        if not isinstance(value, str) or not value.strip():
            raise InvalidMappingError("A function, parameter or return name is required")
        text = self.document.expand(value.strip())
        return iri(text if ABSOLUTE_IRI.match(text) else str(RML_FN[text]), "function name")

    def function(self, node, spec):
        name = spec.get(c.YARRRML_FUNCTION)
        output = spec.get(c.YARRRML_RETURN)
        if isinstance(name, list):
            name, output = expression_pair(name, "A function and return")
        with node.nested(RML.functionExecution) as execution:
            execution.property(RML.function, self.function_name(name))
            parameters = spec.get(c.YARRRML_PARAMETERS, [])
            for parameter in sequence(parameters):
                if isinstance(parameter, list):
                    if len(parameter) == 3 and parameter[2] == "s":
                        parameter = parameter[:2]  # Historical parameter scope.
                    if len(parameter) != 2:
                        raise InvalidMappingError("A function input must be a parameter and a value")
                    param_name, param_value = parameter
                else:
                    definition = keys(mapping(parameter, "Function input"), c.YARRRML_PARAMETER, c.YARRRML_VALUE)
                    param_name = definition.get(c.YARRRML_PARAMETER)
                    param_value = definition.get(c.YARRRML_VALUE)
                with execution.nested(RML.input) as parameter_map:
                    parameter_map.property(RML.parameter, self.function_name(param_name))
                    with parameter_map.nested(RML.inputValueMap) as input_value:
                        self.term(input_value, term_spec(param_value), "inputValue")
        if output is not None:
            node.property(RML["return"], self.function_name(output))

    def conditions(self, node, conditions):
        for condition in condition_specs(conditions):
            if isinstance(condition, list):
                child, parent = expression_pair(condition, "An equality condition")
                spec = {c.YARRRML_PARAMETERS: [["param", child], ["compared", parent]]}
            else:
                spec = keys(mapping(condition, "Condition"), *TERM_KEYS)
            name = spec.get(c.YARRRML_FUNCTION)
            if name in (None, "equal"):
                params = []
                for item in sequence(spec.get(c.YARRRML_PARAMETERS, [])):
                    if isinstance(item, dict):
                        definition = keys(item, c.YARRRML_PARAMETER, c.YARRRML_VALUE)
                        key, value = definition.get(c.YARRRML_PARAMETER), definition.get(c.YARRRML_VALUE)
                    elif isinstance(item, list) and len(item) == 2:
                        key, value = item
                    else:
                        raise InvalidMappingError("An equality condition requires two parameters")
                    params.append([{"str1": "param", "str2": "compared"}.get(key, key), value])
                spec = {**spec, c.YARRRML_FUNCTION: "equals", c.YARRRML_PARAMETERS: params}
            with node.nested(RML.condition) as condition_map:
                self.function(condition_map, spec)

    def joins(self, node, conditions):
        for child, parent in conditions:
            with node.nested(RML.joinCondition) as condition:
                with condition.nested(RML.childMap) as child_map:
                    self.expression(child_map, child)
                with condition.nested(RML.parentMap) as parent_map:
                    self.expression(parent_map, parent)
