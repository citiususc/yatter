"""Read YAML scalars without losing lexical forms needed by the RML profile."""

from ruamel.yaml import YAML
from ruamel.yaml.constructor import SafeConstructor


class YamlInteger(int):
    pass


class YamlFloat(float):
    pass


class MappingConstructor(SafeConstructor):
    def construct_yaml_int(self, node):
        value = YamlInteger(super().construct_yaml_int(node))
        value.yaml_lexical = node.value
        return value

    def construct_yaml_float(self, node):
        value = YamlFloat(super().construct_yaml_float(node))
        value.yaml_lexical = node.value
        return value


MappingConstructor.add_constructor("tag:yaml.org,2002:int", MappingConstructor.construct_yaml_int)
MappingConstructor.add_constructor("tag:yaml.org,2002:float", MappingConstructor.construct_yaml_float)
MappingConstructor.add_constructor("tag:yaml.org,2002:timestamp", MappingConstructor.construct_yaml_str)


def load_mapping(stream):
    parser = YAML(typ="safe", pure=True)
    parser.Constructor = MappingConstructor
    return parser.load(stream)
