from io import StringIO

import pytest
from rdflib import Literal, Namespace, RDF
from rdflib.collection import Collection

import yatter
from conformance.cases import check_rules
from conformance.rml_compare import parse_rules

RML = Namespace("http://w3id.org/rml/")
HTV = Namespace("http://www.w3.org/2011/http#")
RMLE = Namespace("https://w3id.org/imec/rml/ns/extensions#")


def test_http_requests_roundtrip():
    document = yatter.load_mapping(StringIO("""
        authentications:
          auth:
            type: cssclientcredentials
            email: person@example.test
            password: example
            webId: https://example.test/person
            oidcIssuer: https://example.test/
        sources:
          input:
            type: directhttprequest
            access: https://example.test/items.json
            headers: [{name: Accept, value: application/json}, {name: X-Example, value: test}]
            iterator: $.items[*]
        targets:
          output:
            type: linkedhttprequest
            access: https://example.test/person
            methodName: PUT
            rel: acl
            authentication: auth
            serialization: turtle
        mappings:
          items:
            sources: input
            s: {value: 'https://example.test/items/$(id)', targets: output}
            po: [[foaf:name, $(name)]]
    """))
    rules = parse_rules(yatter.translate(document), data=True)
    source = next(rules.subjects(RDF.type, RMLE.DirectHttpRequest))
    assert rules.value(source, HTV.absoluteURI) == Literal("https://example.test/items.json")
    headers = list(Collection(rules, rules.value(source, HTV.headers)))
    assert [str(rules.value(header, HTV.fieldName)) for header in headers] == ["Accept", "X-Example"]
    target = next(rules.subjects(RDF.type, RMLE.LinkedHttpRequest))
    assert rules.value(target, RMLE.linkRelation) == Literal("acl")
    assert rules.value(target, HTV.methodName) == Literal("PUT")
    assert (rules.value(target, RMLE.userAuthentication), RDF.type, RMLE.CssClientCredentialsAuthentication) in rules
    check_rules(rules, parse_rules(yatter.translate(yatter.inverse_translate(rules)), data=True))


def test_xpath_namespaces_require_xpath(caplog):
    mapping = {
        "mappings": {"row": {"sources": {
            "access": "row.csv", "namespaces": {"ex": "https://example.test/"}
        }, "subjects": "https://example.test/row"}},
    }
    assert yatter.translate(mapping) is None
    assert "namespaces require the XPath" in caplog.text


@pytest.mark.parametrize("reference_formulation", ["css3", "sparqlcsv"])
def test_extended_reference_formulations(reference_formulation):
    mapping = {
        "mappings": {"row": {"sources": {
            "access": "data", "referenceFormulation": reference_formulation, "iterator": "item",
        }, "s": "https://example.test/$(id)"}},
    }
    rules = parse_rules(yatter.translate(mapping), data=True)
    expected = RML.CSS3 if reference_formulation == "css3" else Namespace(
        "http://www.w3.org/ns/formats/"
    ).SPARQL_Results_CSV
    assert list(rules.objects(None, RML.referenceFormulation)) == [expected]
    check_rules(rules, parse_rules(yatter.translate(yatter.inverse_translate(rules)), data=True))


def test_dynamic_http_targets_generate_rules_and_roundtrip():
    document = yatter.load_mapping(StringIO("""
        sources:
          people: people.csv~csv
          nicknames: nicknames.csv~csv
        targets:
          per_person:
            source: people
            id: 'target_$(id)'
            type: directhttprequest
            access: 'https://example.test/people/$(id)'
            headers: [{name: X-Example, value: 'Person $(id)'}]
            serialization: turtle
        mappings:
          people_mapping:
            sources: people
            s: {value: 'https://example.test/$(id)', targets: per_person}
          nickname_mapping:
            sources: nicknames
            s: {value: 'https://example.test/$(person)', targets: 'target_$(person)'}
            po: [[foaf:nick, $(nickname)]]
    """))
    rules = parse_rules(yatter.translate(document), data=True)
    assert set(rules.objects(None, RML["class"])) == {
        RML.LogicalTarget, RML.Target, RMLE.DirectHttpRequest, HTV.RequestHeader,
    }
    assert sorted(str(rules.value(node, RML.template)) for node in rules.objects(None, RMLE.logicalTargetMap)) == [
        "target_{id}", "target_{person}",
    ]
    assert len(list(rules.subjects(RML.logicalTarget, RMLE.ThisMapping))) == 4
    check_rules(rules, parse_rules(yatter.translate(yatter.inverse_translate(rules)), data=True))


def test_incrml_change_operations_and_ldes_roundtrip():
    document = yatter.load_mapping(StringIO("""
        prefixes:
          ex: https://example.test/
        sources:
          input: [readings.json~jsonpath, '$.data[*]']
        targets:
          stream:
            access: output.nq
            ldes: {id: 'ex:events', generateImmutableIRI: true}
        mappings:
          reading:
            sources: input
            s: {value: 'ex:reading/$(id)', targets: stream}
            po: [[a, 'ex:Reading'], ['ex:temperature', $(temperature)]]
            changeDetection:
              update:
                explicit: false
                watchedProperties: [$(temperature)]
                mappingAdd:
                  sources: {iterator: '$.update[*]'}
              delete:
                mappingAdd:
                  graphs: 'ex:deleted'
    """))
    rules = parse_rules(yatter.translate(document), data=True)
    assert {str(value).rsplit("#", 1)[1] for value in rules.objects(None, RML.function)} == {
        "implicitUpdate", "explicitDelete",
    }
    assert Literal("temperature={temperature}") in rules.objects(None, RML.template)
    assert Literal("$.update[*]") in rules.objects(None, RML.iterator)
    assert list(rules.objects(None, Namespace("http://semweb.mmlab.be/ns/rml-target#").ldes))
    check_rules(rules, parse_rules(yatter.translate(yatter.inverse_translate(rules)), data=True))


def test_yaml_core_schema_keeps_unquoted_dates_as_strings():
    document = yatter.load_mapping(StringIO("""
        mappings:
          row:
            s: 'https://example.test/row'
            po: [[dcterms:created, 2026-12-17]]
    """))
    rules = parse_rules(yatter.translate(document), data=True)
    assert Literal("2026-12-17") in rules.objects(None, RML.constant)


def test_expression_error_reports_unescaped_parenthesis(caplog):
    mapping = {"mappings": {"row": {"s": "https://example.test/$(data(field))"}}}
    assert yatter.translate(mapping) is None
    assert "malformed reference" in caplog.text


def test_inverse_preserves_escaped_prefix_in_literal_template():
    document = yatter.load_mapping(StringIO(r"""
        mappings:
          row:
            sources: data.csv~csv
            s: 'https://example.test/row'
            po: [[foaf:name, 'foaf\:$(name)']]
    """))
    rules = parse_rules(yatter.translate(document), data=True)
    assert Literal("foaf:{name}") in rules.objects(None, RML.template)
    check_rules(rules, parse_rules(yatter.translate(yatter.inverse_translate(rules)), data=True))


def test_wot_security_accepts_value_shortcut():
    document = yatter.load_mapping(StringIO("""
        mappings:
          temperature:
            sources:
              type: wot
              access: https://example.test/weather.json
              security: {type: apikey, in: header, name: X-Example, v: test}
            s: 'https://example.test/temperature'
    """))
    rules = parse_rules(yatter.translate(document), data=True)
    security = Namespace("https://www.w3.org/2019/wot/security#")
    assert Literal("test") in rules.objects(None, security.value)
    check_rules(rules, parse_rules(yatter.translate(yatter.inverse_translate(rules)), data=True))


@pytest.mark.parametrize("operation", ["create", "update", "delete"])
@pytest.mark.parametrize("explicit", [True, False])
def test_incrml_operations(operation, explicit):
    mapping = {
        "mappings": {"row": {
            "sources": "data.csv~csv",
            "s": "https://example.test/row/$(id)",
            "changeDetection": {operation: {"explicit": explicit}},
        }},
    }
    rules = parse_rules(yatter.translate(mapping), data=True)
    names = [str(function).rsplit("#", 1)[1] for function in rules.objects(None, RML.function)]
    assert names == [f"{'explicit' if explicit else 'implicit'}{operation.capitalize()}"]
    check_rules(rules, parse_rules(yatter.translate(yatter.inverse_translate(rules)), data=True))


def test_dynamic_target_can_select_destination_type_from_source():
    document = yatter.load_mapping(StringIO("""
        sources:
          config: config.csv~csv
        targets:
          output:
            source: config
            type: $(transport)
            access: $(destination)
            serialization: $(format)
            encoding: $(charset)
            id: 'target_$(id)'
        mappings:
          item:
            sources: config
            subjects: {value: 'https://example.test/$(id)', targets: output}
            po: [[foaf:name, $(name)]]
    """))
    rules = parse_rules(yatter.translate(document), data=True)
    physical_types = {str(value) for value in rules.objects(None, RML["class"])}
    assert str(RMLE.DirectHttpRequest) in physical_types
    assert str(RML.FilePath) in physical_types
    assert Literal("transport") in rules.objects(None, RML.reference)
    check_rules(rules, parse_rules(yatter.translate(yatter.inverse_translate(rules)), data=True))


def test_wot_identifiers_follow_declaration_order():
    document = yatter.load_mapping(StringIO("""
        sources:
          view:
            viewOn: second
            fields: {id: $(id)}
          first: {type: wot, access: 'https://example.test/first.json'}
          second: {type: wot, access: 'https://example.test/second.json'}
        mappings:
          reader:
            sources: view
            s: 'https://example.test/$(id)'
    """))
    rules = parse_rules(yatter.translate(document), data=True)
    by_source = {
        str(node).split("#", 1)[1]: str(rules.value(node, RML.source)).split("#", 1)[1]
        for node in rules.subjects(RML.source, unique=True)
    }
    assert by_source == {"first": "propertyAffordance_0", "second": "propertyAffordance_1"}
    check_rules(rules, parse_rules(yatter.translate(yatter.inverse_translate(rules)), data=True))


@pytest.mark.parametrize("kind", ["dcat", "void"])
def test_historical_dump_target_roundtrips(kind):
    mapping = {
        "mappings": {"row": {
            "s": {"value": "https://example.test/row", "targets": {
                "type": kind, "access": "file:///tmp/output.nq",
            }},
        }},
    }
    rules = parse_rules(yatter.translate(mapping), data=True)
    check_rules(rules, parse_rules(yatter.translate(yatter.inverse_translate(rules)), data=True))


def test_dynamic_ldes_target_roundtrips():
    document = yatter.load_mapping(StringIO("""
        sources:
          input: input.csv~csv
        targets:
          dynamic:
            source: input
            access: 'stream-$(id).nq'
            ldes:
              id: 'https://example.test/stream/$(id)'
              generateImmutableIRI: true
        mappings:
          row:
            sources: input
            s: {value: 'https://example.test/$(id)', targets: dynamic}
    """))
    rules = parse_rules(yatter.translate(document), data=True)
    ldes_target = Namespace("http://semweb.mmlab.be/ns/rml-target#").EventStreamTarget
    assert (None, RML["class"], ldes_target) in rules
    check_rules(rules, parse_rules(yatter.translate(yatter.inverse_translate(rules)), data=True))
