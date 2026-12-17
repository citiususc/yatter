"""Translate descriptions from the YARRRML HTTP Request Access extension."""

from rdflib import Literal, Namespace, RDF
from rdflib.collection import Collection

from .errors import InvalidMappingError
from .standard_document import absolute_iri, mapping, sequence

HTV = Namespace("http://www.w3.org/2011/http#")
RMLE = Namespace("https://w3id.org/imec/rml/ns/extensions#")
REQUEST_CLASSES = {
    "directhttprequest": RMLE.DirectHttpRequest,
    "linkedhttprequest": RMLE.LinkedHttpRequest,
}
AUTHENTICATION_FIELDS = {
    "email": RMLE.authEmail, "password": RMLE.authPassword,
    "webId": RMLE.authWebId, "oidcIssuer": RMLE.authOidcIssuer,
}


class HttpRequests:
    def __init__(self, document):
        self.document = document
        self.authentications = {}
        for name, description in mapping(
            document.data.get("authentications", {}), "Authentications"
        ).items():
            spec = mapping(description, "Authentication")
            if spec.get("type") != "cssclientcredentials":
                raise InvalidMappingError(f"Unknown authentication type: {spec.get('type')!r}")
            node = document.turtle.block()
            node.types(RMLE.CssClientCredentialsAuthentication)
            for key, prop in AUTHENTICATION_FIELDS.items():
                if key not in spec:
                    raise InvalidMappingError(f"Authentication {name!r} requires {key}")
                value = spec[key]
                node.property(prop, absolute_iri(value, key) if key in {"webId", "oidcIssuer"} else Literal(value))
            rule = document.rule(name)
            document.turtle.statement(rule, node)
            self.authentications[name] = rule

    def request(self, spec, access, kind, role):
        node = self.document.turtle.block()
        node.types(role, REQUEST_CLASSES[kind])
        absolute_iri(access, "HTTP request access")
        if kind == "linkedhttprequest":
            relation = spec.get("rel")
            if not isinstance(relation, str) or not relation:
                raise InvalidMappingError("A linked HTTP request requires rel")
            node.property(RMLE.linkingAbsoluteURI, Literal(access))
            node.property(RMLE.linkRelation, Literal(relation))
        else:
            node.property(HTV.absoluteURI, Literal(access))

        if "methodName" in spec:
            node.property(HTV.methodName, Literal(spec["methodName"]))
        if "headers" in spec:
            headers = []
            for description in sequence(spec["headers"]):
                header = mapping(description, "HTTP header")
                if not all(isinstance(header.get(key), str) for key in ("name", "value")):
                    raise InvalidMappingError("An HTTP header requires a name and a value")
                entry = self.document.turtle.block()
                entry.types(HTV.RequestHeader)
                entry.property(HTV.fieldName, Literal(header["name"]))
                entry.property(HTV.fieldValue, Literal(header["value"]))
                headers.append(entry)
            node.collection(HTV.headers, headers)
        if "authentication" in spec:
            name = spec["authentication"]
            if not isinstance(name, str) or name not in self.authentications:
                raise InvalidMappingError(f"Undefined HTTP authentication: {name!r}")
            node.property(RMLE.userAuthentication, self.authentications[name])
        return node


def read_request(graph, node, rule_name):
    kind = next((name for name, cls in REQUEST_CLASSES.items() if (node, RDF.type, cls) in graph), None)
    if kind is None and (node, RDF.type, RMLE.HttpRequest) in graph:
        kind = "directhttprequest"
    if kind is None:
        return None
    access_property = RMLE.linkingAbsoluteURI if kind == "linkedhttprequest" else HTV.absoluteURI
    access = graph.value(node, access_property)
    if access is None:
        raise InvalidMappingError("An HTTP request requires access")
    spec = {"type": kind, "access": str(access)}
    for key, prop in (("rel", RMLE.linkRelation), ("methodName", HTV.methodName)):
        value = graph.value(node, prop)
        if value is not None:
            spec[key] = str(value)
    headers = graph.value(node, HTV.headers)
    if headers is not None:
        spec["headers"] = [
            {"name": str(graph.value(item, HTV.fieldName)), "value": str(graph.value(item, HTV.fieldValue))}
            for item in Collection(graph, headers)
        ]
    auth = graph.value(node, RMLE.userAuthentication)
    if auth is not None:
        spec["authentication"] = rule_name(auth)
    return spec


def read_authentications(graph, rule_name):
    return {
        rule_name(node): {
            "type": "cssclientcredentials",
            **{key: str(graph.value(node, prop)) for key, prop in AUTHENTICATION_FIELDS.items()},
        }
        for node in graph.subjects(RDF.type, RMLE.CssClientCredentialsAuthentication)
    }
