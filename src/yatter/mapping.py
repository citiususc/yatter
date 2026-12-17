from contextvars import ContextVar
from .constants import *
from .constants import _R2RML_EXTENSION_NAMESPACE
from .vocabulary import turtle_term

prefixes_context = ContextVar("yatter_prefixes", default=None)


def get_prefixes():
    return prefixes_context.get() or {}


def add_mapping(mapping, index):
    return f"<{mapping}_{index}> a {turtle_term(R2RML_TRIPLES_MAP)};\n\n"


def add_prefix(data):
    template = []
    common_prefixes = []
    prefixes_context.set(data.get(YARRRML_PREFIXES, {}))
    for prefix, namespace in get_prefixes().items():
        check_common_prefixes(namespace, common_prefixes)
        template.append(f"{RML_PREFIX} {prefix}: <{namespace}>.\n")

    if "r2rml" not in common_prefixes:
        template.append(RML_PREFIX + " " + R2RML_TERM_PREFIX + " <" + R2RML_NAMESPACE + ">.\n")
    if "rml" not in common_prefixes:
        template.append(RML_PREFIX + " " + RML_TERM_PREFIX + " <" + _R2RML_EXTENSION_NAMESPACE + ">.\n")
    if "rdf" not in common_prefixes:
        template.append(RML_PREFIX + " " + RDF_TERM_PREFIX + " <" + RDF_NAMESPACE + ">.\n")
    if "rdfs" not in common_prefixes:
        template.append(RML_PREFIX + " " + RDFS_TERM_PREFIX + " <" + RDFS_NAMESPACE + ">.\n")
    if "xsd" not in common_prefixes:
        template.append(RML_PREFIX + " " + XSD_TERM_PREFIX + " <" + XSD_NAMESPACE + ">.\n")
    if "ql" not in common_prefixes:
        template.append(RML_PREFIX + " " + QL_TERM_PREFIX + " <" + QL_NAMESPACE + ">.\n")
    if "d2rq" not in common_prefixes:
        template.append(RML_PREFIX + " " + D2RQ_TERM_PREFIX + " <" + D2RQ_NAMESPACE + ">.\n")
    if "foaf" not in common_prefixes:
        template.append(RML_PREFIX + " " + FOAF_TERM_PREFIX + " <" + FOAF_NAMESPACE + ">.\n")
    if "schema" not in common_prefixes:
        template.append(RML_PREFIX + " " + SCHEMA_TERM_PREFIX + " <" + SCHEMA_NAMESPACE + ">.\n")
    if "formats" not in common_prefixes:
        template.append(RML_PREFIX + " " + FORMATS_TERM_PREFIX + " <" + FORMATS_NAMESPACE + ">.\n")
    if "comp" not in common_prefixes:
        template.append(RML_PREFIX + " " + COMPRESSION_TERM_PREFIX + " <" + COMPRESSION_NAMESPACE + ">.\n")
    if "void" not in common_prefixes:
        template.append(RML_PREFIX + " " + VOID_TERM_PREFIX + " <" + VOID_NAMESPACE + ">.\n")
    if "fnml" not in common_prefixes:
        template.append(RML_PREFIX + " " + FNML_TERM_PREFIX + " <" + FNML_NAMESPACE + ">.\n")
    if "grel" not in common_prefixes:
        template.append(RML_PREFIX + " " + GREL_TERM_PREFIX + " <" + GREL_NAMESPACE + ">.\n")
    if "base" not in common_prefixes:
        template.append(RML_BASE + " <" + EXAMPLE_NAMESPACE + ">.\n")

    template.append("\n\n")

    return "".join(template)


def check_common_prefixes(prefix_uri, common_prefixes):
    if prefix_uri == R2RML_NAMESPACE:
        common_prefixes.append("r2rml")
    elif prefix_uri == _R2RML_EXTENSION_NAMESPACE:
        common_prefixes.append("rml")
    elif prefix_uri == RDF_NAMESPACE:
        common_prefixes.append("rdf")
    elif prefix_uri == QL_NAMESPACE:
        common_prefixes.append("ql")
    elif prefix_uri == D2RQ_NAMESPACE:
        common_prefixes.append("d2rq")
    elif prefix_uri == RDFS_NAMESPACE:
        common_prefixes.append("rdfs")
    elif prefix_uri == XSD_NAMESPACE:
        common_prefixes.append("xsd")
    elif prefix_uri == FOAF_NAMESPACE:
        common_prefixes.append("foaf")
    elif prefix_uri == SCHEMA_NAMESPACE:
        common_prefixes.append("schema")
    elif prefix_uri == FORMATS_NAMESPACE:
        common_prefixes.append("formats")
    elif prefix_uri == COMPRESSION_NAMESPACE:
        common_prefixes.append("comp")
    elif prefix_uri == VOID_NAMESPACE:
        common_prefixes.append("void")
    elif prefix_uri == FNML_NAMESPACE:
        common_prefixes.append("fnml")
    elif prefix_uri == GREL_NAMESPACE:
        common_prefixes.append("grel")


def add_inverse_prefix(rdf_mapping):
    prefixes = {}
    for prefix, uri in rdf_mapping.namespaces():
        if prefix:
            prefixes[prefix] = uri.toPython()
    return prefixes


def merge_mapping_section_by_key(key, yarrrml_list):
    output = {key: {}}
    for yarrrml_mapping in yarrrml_list:
        output[key] = output[key] | yarrrml_mapping
    return output
