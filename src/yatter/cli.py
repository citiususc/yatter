import argparse
from pathlib import Path

import rdflib
from pyjelly.integrations.rdflib.serialize import SerializerOptions, StreamParameters
from rdflib import Graph
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from . import inverse_translation, merge_mappings, translate
from .constants import MAPPING_FORMATS, RML_NAMESPACE, logger
from .errors import InvalidMappingError
from .yaml_loader import load_mapping


def parse_rdf(*args, **kwargs):
    normalize = rdflib.NORMALIZE_LITERALS
    try:
        rdflib.NORMALIZE_LITERALS = False
        return Graph().parse(*args, **kwargs)
    finally:
        rdflib.NORMALIZE_LITERALS = normalize


def write_results(args, mapping):
    output = Path(args.output_mapping_path)
    if isinstance(mapping, str):
        if output.name.endswith(".jelly"):
            graph = parse_rdf(data=mapping, format="turtle", publicID=output.resolve().as_uri())
            options = SerializerOptions(params=StreamParameters(namespace_declarations=True))
            graph.serialize(output, format="jelly", options=options)
        else:
            output.write_text(mapping, encoding="utf-8")
    elif isinstance(mapping, dict):
        yaml = YAML()
        yaml.width = 3000
        yaml.default_flow_style = False
        with output.open("wb") as stream:
            yaml.dump(mapping, stream)


def parse_inputs(args):
    yaml = YAML(typ="safe", pure=True)
    if args.input_mapping_path and args.output_mapping_path:
        source = Path(args.input_mapping_path)
        input_format = MAPPING_FORMATS[args.format or "RML"]
        if source.name.endswith((".yml", ".yaml")):
            with source.open("rb") as stream:
                input_data = load_mapping(stream) if input_format == RML_NAMESPACE else yaml.load(stream)
        elif source.name.endswith((".ttl", ".rml", ".r2rml")):
            input_data = parse_rdf(source, format="turtle")
        elif source.name.endswith(".jelly"):
            input_data = parse_rdf(source, format="jelly")
        else:
            logger.error("Input mapping does not have a valid extension (.yml, .yaml, .ttl, .rml, .r2rml or .jelly)")
            raise ValueError("Change your mapping extension to a valid one")

        return input_format, input_data

    if args.merge_mapping:
        mappings = []
        for path in args.merge_mapping:
            with open(path, "rb") as stream:
                mappings.append(yaml.load(stream))
        return RML_NAMESPACE, mappings

    message = "No correct arguments, run python3 -m yatter -h to see the help"
    logger.error(message)
    raise ValueError(message)


def define_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("-i", "--input_mapping_path", required=False, help="Input mapping path in YARRRML or RML")
    parser.add_argument("-o", "--output_mapping_path", required=False, help="Output path for the generated mapping")
    parser.add_argument("-m", "--merge_mapping", nargs="*", required=False, help="List of mappings to be merged")
    parser.add_argument("-f", "--format", required=False,
                        choices=tuple(MAPPING_FORMATS),
                        help="Mapping format (RML by default)")
    return parser


def main():
    args = define_args().parse_args()
    try:
        mapping_format, mapping_data = parse_inputs(args)
        if isinstance(mapping_data, Graph):
            mapping_content = inverse_translation(mapping_data, mapping_format)
        elif args.merge_mapping:
            mapping_content = merge_mappings(mapping_data)
        else:
            mapping_content = translate(mapping_data, mapping_format)
    except (InvalidMappingError, YAMLError) as error:
        logger.error("%s", error)
        return 1
    if mapping_content is None:
        return 1
    write_results(args, mapping_content)
    return 0
