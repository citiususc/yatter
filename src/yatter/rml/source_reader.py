"""Recover YARRRML source descriptions from RML access triples."""

import rdflib

from .. import constants as c
from ..errors import InvalidMappingError


def get_core_logical_source(logical_source_id, rdf_mapping):
    vocabulary = rdflib.Namespace(c.RML_NAMESPACE)
    source = rdf_mapping.value(logical_source_id, vocabulary.source)
    formulation = rdf_mapping.value(logical_source_id, vocabulary.referenceFormulation)
    namespaces = None
    if (formulation, rdflib.RDF.type, vocabulary.XPathReferenceFormulation) in rdf_mapping:
        namespaces = {
            str(rdf_mapping.value(node, vocabulary.namespacePrefix)):
            str(rdf_mapping.value(node, vocabulary.namespaceURL))
            for node in rdf_mapping.objects(formulation, vocabulary.namespace)
        }
        formulation = vocabulary.XPath
    sparql_csv = rdflib.URIRef(c.FORMATS_NAMESPACE + "SPARQL_Results_CSV")
    if formulation == sparql_csv:
        formulation = vocabulary.SPARQLCSV
    iterator = rdf_mapping.value(logical_source_id, vocabulary.iterator)
    if source is None or isinstance(source, rdflib.Literal):
        raise InvalidMappingError("RML-Core logical source requires a source resource")
    path = rdf_mapping.value(source, vocabulary.path)
    csvw = rdflib.Namespace(c.CSVW_NAMESPACE)
    csv_url = rdf_mapping.value(source, csvw.url)
    if path is not None or csv_url is not None:
        if formulation and not str(formulation).startswith(c.RML_NAMESPACE):
            raise InvalidMappingError("Unsupported RML-Core reference formulation")
        formulation_name = str(formulation).removeprefix(c.RML_NAMESPACE).lower() if formulation else "csv"
        options = read_source_options(rdf_mapping, source, vocabulary)
        if options or csv_url is not None or namespaces is not None:
            result = {
                c.YARRRML_ACCESS: str(path if path is not None else csv_url),
                c.YARRRML_REFERENCE_FORMULATION: formulation_name,
                **options,
            }
            if iterator is not None:
                result[c.YARRRML_ITERATOR] = str(iterator)
            if namespaces is not None:
                result["namespaces"] = namespaces
            dialect = rdf_mapping.value(source, csvw.dialect)
            delimiter = rdf_mapping.value(dialect, csvw.delimiter) if dialect is not None else None
            if delimiter is not None:
                result[c.YARRRML_DELIMITER] = str(delimiter)
            return result
        result = [str(path) + "~" + formulation_name]
        if iterator is not None:
            result.append(str(iterator))
        return result
    d2rq = rdflib.Namespace(c.D2RQ_NAMESPACE)
    dsn = rdf_mapping.value(source, d2rq.jdbcDSN)
    if dsn is None:
        sd = rdflib.Namespace(c.SD_NAMESPACE)
        kg4di = rdflib.Namespace(c.KG4DI_NAMESPACE)
        name = rdf_mapping.value(source, sd.name)
        if name is not None and (source, rdflib.RDF.type, sd.DatasetSpecification) in rdf_mapping:
            definer = rdf_mapping.value(formulation, kg4di.definedBy)
            if formulation is None or definer is None:
                raise InvalidMappingError("In-memory source requires a formulation and structure definer")
            result = {
                c.YARRRML_ACCESS: "$(" + str(name) + ")",
                c.YARRRML_REFERENCE_FORMULATION: str(formulation).rsplit("#", 1)[-1],
                c.YARRRML_STRUCTURE_DEFINER: str(definer),
            }
            if iterator is not None:
                result[c.YARRRML_ITERATOR] = str(iterator)
            transformation = rdf_mapping.value(source, sd.hasDataTransformation)
            if transformation is not None:
                specification = {}
                requirements = rdf_mapping.value(transformation, sd.hasSoftwareRequirements)
                code = rdf_mapping.value(transformation, sd.hasSourceCode)
                language = rdf_mapping.value(code, sd.programmingLanguage) if code is not None else None
                if requirements is not None:
                    specification[c.YARRRML_SOFTWARE_REQUIREMENTS] = str(requirements)
                if language is not None:
                    specification[c.YARRRML_PROGRAMMING_LANGUAGE] = str(language)
                result[c.YARRRML_SOFTWARE_SPECIFICATION] = specification
            return result
        if isinstance(source, rdflib.URIRef) and str(source).startswith(("http://", "https://")):
            result = {c.YARRRML_ACCESS: str(source), **read_source_options(rdf_mapping, source, vocabulary)}
            service = rdflib.Namespace(c.SPARQL_SERVICE_NAMESPACE)
            endpoint = rdf_mapping.value(source, service.endpoint)
            if endpoint is not None:
                result.update({c.YARRRML_ACCESS: str(endpoint), c.YARRRML_TYPE: "sparql"})
            if formulation is not None:
                result[c.YARRRML_REFERENCE_FORMULATION] = str(formulation).removeprefix(c.RML_NAMESPACE).lower()
            if iterator is not None:
                result[c.YARRRML_ITERATOR] = str(iterator)
            if namespaces is not None:
                result["namespaces"] = namespaces
            return result
        raise InvalidMappingError("Unsupported RML-Core source access description")
    if formulation not in (vocabulary[c.RML_SQL_QUERY_FORMULATION], vocabulary[c.RML_SQL_TABLE_FORMULATION]) or iterator is None:
        raise InvalidMappingError("Database source requires a SQL formulation and iterator")
    result = {
        c.YARRRML_ACCESS: str(dsn),
        c.YARRRML_REFERENCE_FORMULATION: str(formulation).removeprefix(c.RML_NAMESPACE).lower(),
        c.YARRRML_ITERATOR: str(iterator),
    }
    username = rdf_mapping.value(source, d2rq.username)
    password = rdf_mapping.value(source, d2rq.password)
    if username is not None or password is not None:
        result[c.YARRRML_CREDENTIALS] = {}
        if username is not None:
            result[c.YARRRML_CREDENTIALS][c.YARRRML_USERNAME] = str(username)
        if password is not None:
            result[c.YARRRML_CREDENTIALS][c.YARRRML_PASSWORD] = str(password)
    driver = rdf_mapping.value(source, d2rq.jdbcDriver)
    if driver is not None:
        drivers = {**c.YARRRML_DATABASES_DRIVER, **c.STANDARD_DATABASE_DRIVERS}
        if str(driver) == c.YARRRML_DATABASES_DRIVER["mysql"]:
            drivers = {"mysql": str(driver), **{k: v for k, v in drivers.items() if k != "mysql"}}
        for name, driver_name in drivers.items():
            if str(driver) == driver_name:
                result[c.YARRRML_TYPE] = name
                break
        else:
            raise InvalidMappingError("Unsupported database driver cannot be represented in YARRRML")
    result.update(read_source_options(rdf_mapping, source, vocabulary))
    return result



def read_source_options(graph, source, vocabulary):
    result = {}
    root = graph.value(source, vocabulary.root)
    if root is not None:
        roots = {vocabulary[local]: name for name, local in c.STANDARD_ROOTS.items()}
        if root not in roots:
            raise InvalidMappingError(f"Unknown source or target root: {root}")
        result[c.YARRRML_ROOT] = roots[root]
    for key in (c.YARRRML_COMPRESSION, c.YARRRML_ENCODING):
        value = graph.value(source, vocabulary[key])
        if value is not None:
            result[key] = str(value).removeprefix(c.RML_NAMESPACE).lower()
    nulls = [str(null) for null in graph.objects(source, vocabulary.null)]
    if nulls:
        result[c.YARRRML_NULL_VALUES] = nulls
    return result
