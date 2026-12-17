"""Public API for translating and merging mappings."""

from io import StringIO

import rdflib
import ruamel.yaml as yaml
from rdflib.plugins.parsers.notation3 import BadSyntax

from .constants import *  # Re-export vocabulary constants for existing callers.
from .constants import _R2RML_EXTENSION_NAMESPACE
from .errors import InvalidMappingError
from .function import add_functions
from .inverse_predicateobject import add_inverse_pom
from .mapping import add_inverse_prefix, add_mapping, add_prefix, merge_mapping_section_by_key
from .normalization import normalize
from .predicateobject import add_predicate_object_maps
from .rml.forward import translate_rml as _translate_to_rml
from .rml.inverse import translate_to_yarrrml as _translate_from_rml
from .source import add_inverse_source, add_table, generate_database_connections
from .subject import add_inverse_subject, add_subject
from .target import add_logical_targets
from .yaml_loader import load_mapping


def translate(yarrrml_data, mapping_format=RML_NAMESPACE):
    """Translate a loaded YARRRML document to RML or R2RML Turtle."""
    if mapping_format not in MAPPING_FORMATS.values():
        raise ValueError(f"Unknown mapping format: {mapping_format}")
    logger.info("Translating YARRRML mapping to [R2]RML")
    try:
        if mapping_format == RML_NAMESPACE:
            return _translate_to_rml(yarrrml_data)
        return _translate_r2rml(yarrrml_data)
    except InvalidMappingError as error:
        logger.error("ERROR: The YARRRML mapping has not been translated")
        logger.error(str(error))
        return None


def _translate_r2rml(yarrrml_data):
    external_sources = {}
    external_targets = {}
    yarrrml_data = normalize(yarrrml_data, external_sources, external_targets)
    output = [add_prefix(yarrrml_data)]
    output.extend(generate_database_connections(yarrrml_data, external_sources))
    output.extend(add_logical_targets(yarrrml_data, external_targets))
    output.extend(add_functions(yarrrml_data))
    for mapping in yarrrml_data.get(YARRRML_MAPPINGS):
        tables = add_table(yarrrml_data, mapping)
        subjects = add_subject(yarrrml_data, mapping)
        predicates = add_predicate_object_maps(yarrrml_data, mapping)
        index = 0
        for table in tables:
            for subject in subjects:
                statement = add_mapping(mapping, index) + table + subject + predicates
                output.append(statement[:-2] + ".\n\n\n")
                index += 1

    logger.info("RML content is created!")
    rml_mapping_string = "".join(output)
    try:
        graph = rdflib.Graph()
        graph.parse(data=rml_mapping_string, format="turtle")
        logger.info("Mapping has been syntactically validated.")
    except BadSyntax as error:
        logger.error("ERROR: There is a syntactic error in the generated mapping")
        logger.error(str(error))
        return None

    logger.info("Translation has finished successfully.")

    return rml_mapping_string


def inverse_translation(rdf_mapping, mapping_format=RML_NAMESPACE):
    """Translate an RDF mapping graph to a YARRRML document."""
    if mapping_format not in MAPPING_FORMATS.values():
        raise ValueError(f"Unknown mapping format: {mapping_format}")
    logger.info("Translating [R2]RML mappings to YARRRML")
    if mapping_format == RML_NAMESPACE:
        return _translate_from_rml(rdf_mapping)
    return _translate_from_r2rml(rdf_mapping)


def _translate_from_r2rml(rdf_mapping):
    yarrrml_mapping = {YARRRML_PREFIXES: {}, YARRRML_MAPPINGS: {}}
    rdf_mapping.bind('rr', rdflib.term.URIRef(R2RML_NAMESPACE), replace=True)
    rdf_mapping.bind('rml', rdflib.term.URIRef(_R2RML_EXTENSION_NAMESPACE), replace=True)
    rdf_mapping.bind('ql', rdflib.term.URIRef(QL_NAMESPACE), replace=True)
    yarrrml_mapping[YARRRML_PREFIXES] = add_inverse_prefix(rdf_mapping)
    triples_map = rdf_mapping.subjects(rdflib.URIRef(R2RML_LOGICAL_TABLE), unique=True)

    for tm in triples_map:
        tm_name = tm.split("/")[-1].split("#")[-1]
        yarrrml_tm = {YARRRML_SOURCES: [add_inverse_source(tm, rdf_mapping)]}
        subject, classes = add_inverse_subject(tm, rdf_mapping)
        yarrrml_tm.update(subject)
        yarrrml_tm[YARRRML_PREDICATEOBJECT_SHORT] = add_inverse_pom(
            tm, rdf_mapping, classes, yarrrml_mapping[YARRRML_PREFIXES]
        )
        yarrrml_mapping[YARRRML_MAPPINGS][tm_name] = yarrrml_tm

    logger.info("Translation has finished successfully.")
    return yarrrml_mapping


def inverse_translate(rdf_mapping, mapping_format=RML_NAMESPACE):
    """Compatibility alias for inverse_translation."""
    return inverse_translation(rdf_mapping, mapping_format)


def merge_mappings(yarrrrml_list):
    combined_mapping = {YARRRML_MAPPINGS: {}}
    prefixes_list = [
        mapping.get(YARRRML_PREFIXES, {}) for mapping in yarrrrml_list
    ]
    combined_mapping = combined_mapping | merge_mapping_section_by_key(YARRRML_PREFIXES, prefixes_list)

    triples_map_ids = dict.fromkeys(
        individual_id
        for mapping in yarrrrml_list
        for individual_id in mapping.get(YARRRML_MAPPINGS, {})
    )
    for individual_id in triples_map_ids:
        mapping_content_list = []
        for mapping in yarrrrml_list:
            if individual_id in mapping.get(YARRRML_MAPPINGS, {}):
                mapping_content_list.append(
                    mapping[YARRRML_MAPPINGS][individual_id]
                )
        combined_mapping[YARRRML_MAPPINGS] = combined_mapping[YARRRML_MAPPINGS] | merge_mapping_section_by_key(individual_id, mapping_content_list)

    stream = StringIO()
    yaml.YAML().dump(combined_mapping, stream)
    return stream.getvalue()
