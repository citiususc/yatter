import rdflib
from .constants import *
from .vocabulary import turtle_term
from .errors import InvalidMappingError




def add_table(data, mapping):
    table_template = "\t" + turtle_term(R2RML_LOGICAL_TABLE) + " [\n\t\ta " + turtle_term(R2RML_LOGICAL_TABLE_CLASS) + \
                     ";\n\t\t"

    final_list = []
    sources = data.get(YARRRML_MAPPINGS).get(mapping).get(YARRRML_SOURCES)
    for source in sources:
        sql_version = False
        db_identifier = mapping
        if YARRRML_ACCESS in source and YARRRML_QUERY in source:
            r2rml_access = database_source(mapping, source, db_identifier)
            sql_version = True
        elif YARRRML_QUERY in source:
            r2rml_access = turtle_term(R2RML_SQL_QUERY) + " \"" + source.get(YARRRML_QUERY).replace("\n", " ").replace("\"",
                                                                                                          "\\\"") + "\""
        elif YARRRML_TABLE in source:
            r2rml_access = turtle_term(R2RML_TABLE_NAME) + " \"" + source.get(YARRRML_TABLE) + "\""
        else:
            raise InvalidMappingError(
                f"ERROR: table or query is not provided in {source} of mapping {mapping}"
            )
        if not sql_version:
            if YARRRML_QUERY_FORMULATION in source:
                r2rml_access += ";\n\t\t" + turtle_term(R2RML_SQL_VERSION) + " " + R2RML_TERM_PREFIX + source.get(YARRRML_QUERY_FORMULATION).upper()
            else:
                r2rml_access += ";\n\t\t" + turtle_term(R2RML_SQL_VERSION) + " " + turtle_term(R2RML_SQL_VERSION_DEFAULT)
            r2rml_access += "\n\t];\n"
        final_list.append(table_template + r2rml_access)
    return final_list



def database_source(mapping, source, db_identifier):
    source_rdf = ""
    if YARRRML_ACCESS in source:
        if YARRRML_CREDENTIALS in source:
            if YARRRML_TYPE in source:
                source_rdf += "<DataSource_" + str(db_identifier) + ">;\n\t\t"
                if YARRRML_QUERY in source:
                    source_rdf += turtle_term(RML_QUERY) + " \"" + source.get(YARRRML_QUERY).replace("\n", " ").replace("\"",
                                                                                                           "\\\"") + "\""
                elif YARRRML_TABLE in source:
                    source_rdf += turtle_term(R2RML_TABLE_NAME) + " \"" + source.get(YARRRML_TABLE) + "\""
                if YARRRML_REFERENCE_FORMULATION in source:
                    source_rdf += ";\n\t\t" + turtle_term(RML_REFERENCE_FORMULATION) + " " + QL_TERM_PREFIX \
                                  + switch_in_reference_formulation(source.get(YARRRML_REFERENCE_FORMULATION)).upper()
                if YARRRML_QUERY_FORMULATION in source:
                    source_rdf += ";\n\t\t" + turtle_term(R2RML_SQL_VERSION) + " " + R2RML_TERM_PREFIX + source.get(YARRRML_QUERY_FORMULATION).upper()
                else:
                    source_rdf += ";\n\t\t" + turtle_term(R2RML_SQL_VERSION) + " " + turtle_term(R2RML_SQL_VERSION_DEFAULT)
                source_rdf += "\n\t];\n"
        else:
            raise InvalidMappingError(
                f"ERROR: no credentials to get access to source in mapping {mapping}"
            )
    else:
        raise InvalidMappingError(
            f"ERROR: no access to the source in mapping {mapping}"
        )

    return source_rdf


def switch_in_reference_formulation(value, source_extension=None):
    value = value.lower()
    if "json" in value:
        if "path" in value:
            switcher = "json"
        else:
            switcher = "jsonpath"
    elif "x" in value:
        if "path" in value:
            switcher = "xml"
        else:
            switcher = "xpath"
    elif source_extension:
        if source_extension == "xlsx":
            switcher = "xlsx"
        else:
            switcher = value
    else:
        switcher = value
    return switcher


def generate_database_connections(data, external_sources):
    database = []
    for mapping in data.get(YARRRML_MAPPINGS):
        sources = data.get(YARRRML_MAPPINGS).get(mapping).get(YARRRML_SOURCES)
        for source in sources:
            db_identifier = mapping
            for external_Source in external_sources:
                external_source = {k: v for k, v in external_sources[external_Source].items() if k != YARRRML_MAPPINGS}
                if source == external_source:
                    db_identifier = external_Source
                    break
            if YARRRML_QUERY in source and YARRRML_ACCESS in source:
                db_type = source.get(YARRRML_TYPE)
                if db_type in YARRRML_DATABASES_DRIVER:
                    driver = YARRRML_DATABASES_DRIVER[db_type]
                else:
                    driver = None
                access = source.get(YARRRML_ACCESS)
                credentials = source.get(YARRRML_CREDENTIALS, {})
                if not isinstance(credentials, dict):
                    raise InvalidMappingError("Database credentials must be a mapping")
                username = credentials.get(YARRRML_USERNAME)
                password = credentials.get(YARRRML_PASSWORD)

                if driver is None:
                    connection_string = "<DataSource_" + str(db_identifier) + "> a " + turtle_term(D2RQ_DATABASE_CLASS) + ";\n\t" \
                                        + turtle_term(D2RQ_DSN) + " \"" + access + "\";\n\t" \
                                        + turtle_term(D2RQ_USER) + " \"" + username + "\";\n\t" \
                                        + turtle_term(D2RQ_PASS) + " \"" + password + "\".\n\n"
                else:
                    connection_string = "<DataSource_" + str(db_identifier) + "> a " + turtle_term(D2RQ_DATABASE_CLASS) + ";\n\t" \
                                        + turtle_term(D2RQ_DSN) + " \"" + access + "\";\n\t" \
                                        + turtle_term(D2RQ_DRIVER) + " \"" + driver + "\";\n\t" \
                                        + turtle_term(D2RQ_USER) + " \"" + username + "\";\n\t" \
                                        + turtle_term(D2RQ_PASS) + " \"" + password + "\".\n\n"

                if connection_string not in database:
                    database.append(connection_string)

    return database


def add_inverse_source(tm, rdf_mapping):
    predicate = rdflib.URIRef(R2RML_LOGICAL_TABLE)
    source = rdf_mapping.value(tm, predicate)
    if source is None:
        raise InvalidMappingError("Logical Source or Logical Table is not defined in the mapping")
    return get_logical_table(source, rdf_mapping)


def get_core_logical_source(logical_source_id, rdf_mapping):
    vocabulary = rdflib.Namespace(RML_NAMESPACE)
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
    sparql_csv = rdflib.URIRef(FORMATS_NAMESPACE + "SPARQL_Results_CSV")
    if formulation == sparql_csv:
        formulation = vocabulary.SPARQLCSV
    iterator = rdf_mapping.value(logical_source_id, vocabulary.iterator)
    if source is None or isinstance(source, rdflib.Literal):
        raise InvalidMappingError("RML-Core logical source requires a source resource")
    path = rdf_mapping.value(source, vocabulary.path)
    csvw = rdflib.Namespace(CSVW_NAMESPACE)
    csv_url = rdf_mapping.value(source, csvw.url)
    if path is not None or csv_url is not None:
        if formulation and not str(formulation).startswith(RML_NAMESPACE):
            raise InvalidMappingError("Unsupported RML-Core reference formulation")
        formulation_name = str(formulation).removeprefix(RML_NAMESPACE).lower() if formulation else "csv"
        options = read_source_options(rdf_mapping, source, vocabulary)
        if options or csv_url is not None or namespaces is not None:
            result = {
                YARRRML_ACCESS: str(path if path is not None else csv_url),
                YARRRML_REFERENCE_FORMULATION: formulation_name,
                **options,
            }
            if iterator is not None:
                result[YARRRML_ITERATOR] = str(iterator)
            if namespaces is not None:
                result["namespaces"] = namespaces
            dialect = rdf_mapping.value(source, csvw.dialect)
            delimiter = rdf_mapping.value(dialect, csvw.delimiter) if dialect is not None else None
            if delimiter is not None:
                result[YARRRML_DELIMITER] = str(delimiter)
            return result
        result = [str(path) + "~" + formulation_name]
        if iterator is not None:
            result.append(str(iterator))
        return result
    d2rq = rdflib.Namespace(D2RQ_NAMESPACE)
    dsn = rdf_mapping.value(source, d2rq.jdbcDSN)
    if dsn is None:
        sd = rdflib.Namespace(SD_NAMESPACE)
        kg4di = rdflib.Namespace(KG4DI_NAMESPACE)
        name = rdf_mapping.value(source, sd.name)
        if name is not None and (source, rdflib.RDF.type, sd.DatasetSpecification) in rdf_mapping:
            definer = rdf_mapping.value(formulation, kg4di.definedBy)
            if formulation is None or definer is None:
                raise InvalidMappingError("In-memory source requires a formulation and structure definer")
            result = {
                YARRRML_ACCESS: "$(" + str(name) + ")",
                YARRRML_REFERENCE_FORMULATION: str(formulation).rsplit("#", 1)[-1],
                YARRRML_STRUCTURE_DEFINER: str(definer),
            }
            if iterator is not None:
                result[YARRRML_ITERATOR] = str(iterator)
            transformation = rdf_mapping.value(source, sd.hasDataTransformation)
            if transformation is not None:
                specification = {}
                requirements = rdf_mapping.value(transformation, sd.hasSoftwareRequirements)
                code = rdf_mapping.value(transformation, sd.hasSourceCode)
                language = rdf_mapping.value(code, sd.programmingLanguage) if code is not None else None
                if requirements is not None:
                    specification[YARRRML_SOFTWARE_REQUIREMENTS] = str(requirements)
                if language is not None:
                    specification[YARRRML_PROGRAMMING_LANGUAGE] = str(language)
                result[YARRRML_SOFTWARE_SPECIFICATION] = specification
            return result
        if isinstance(source, rdflib.URIRef) and str(source).startswith(("http://", "https://")):
            result = {YARRRML_ACCESS: str(source), **read_source_options(rdf_mapping, source, vocabulary)}
            service = rdflib.Namespace(SPARQL_SERVICE_NAMESPACE)
            endpoint = rdf_mapping.value(source, service.endpoint)
            if endpoint is not None:
                result.update({YARRRML_ACCESS: str(endpoint), YARRRML_TYPE: "sparql"})
            if formulation is not None:
                result[YARRRML_REFERENCE_FORMULATION] = str(formulation).removeprefix(RML_NAMESPACE).lower()
            if iterator is not None:
                result[YARRRML_ITERATOR] = str(iterator)
            if namespaces is not None:
                result["namespaces"] = namespaces
            return result
        raise InvalidMappingError("Unsupported RML-Core source access description")
    if formulation not in (vocabulary[RML_SQL_QUERY_FORMULATION], vocabulary[RML_SQL_TABLE_FORMULATION]) or iterator is None:
        raise InvalidMappingError("Database source requires a SQL formulation and iterator")
    result = {
        YARRRML_ACCESS: str(dsn),
        YARRRML_REFERENCE_FORMULATION: str(formulation).removeprefix(RML_NAMESPACE).lower(),
        YARRRML_ITERATOR: str(iterator),
    }
    username = rdf_mapping.value(source, d2rq.username)
    password = rdf_mapping.value(source, d2rq.password)
    if username is not None or password is not None:
        result[YARRRML_CREDENTIALS] = {}
        if username is not None:
            result[YARRRML_CREDENTIALS][YARRRML_USERNAME] = str(username)
        if password is not None:
            result[YARRRML_CREDENTIALS][YARRRML_PASSWORD] = str(password)
    driver = rdf_mapping.value(source, d2rq.jdbcDriver)
    if driver is not None:
        drivers = {**YARRRML_DATABASES_DRIVER, **STANDARD_DATABASE_DRIVERS}
        if str(driver) == YARRRML_DATABASES_DRIVER["mysql"]:
            drivers = {"mysql": str(driver), **{k: v for k, v in drivers.items() if k != "mysql"}}
        for name, driver_name in drivers.items():
            if str(driver) == driver_name:
                result[YARRRML_TYPE] = name
                break
        else:
            raise InvalidMappingError("Unsupported database driver cannot be represented in YARRRML")
    result.update(read_source_options(rdf_mapping, source, vocabulary))
    return result



def read_source_options(graph, source, vocabulary):
    result = {}
    root = graph.value(source, vocabulary.root)
    if root is not None:
        roots = {vocabulary[local]: name for name, local in STANDARD_ROOTS.items()}
        if root not in roots:
            raise InvalidMappingError(f"Unknown source or target root: {root}")
        result[YARRRML_ROOT] = roots[root]
    for key in (YARRRML_COMPRESSION, YARRRML_ENCODING):
        value = graph.value(source, vocabulary[key])
        if value is not None:
            result[key] = str(value).removeprefix(RML_NAMESPACE).lower()
    nulls = [str(null) for null in graph.objects(source, vocabulary.null)]
    if nulls:
        result[YARRRML_NULL_VALUES] = nulls
    return result


def get_logical_table(logical_table_id, rdf_mapping):
    table_name = rdf_mapping.value(subject=logical_table_id, predicate=rdflib.Namespace(R2RML_NAMESPACE).tableName)
    sql_query = rdf_mapping.value(subject=logical_table_id, predicate=rdflib.Namespace(R2RML_NAMESPACE).sqlQuery)
    sql_version = rdf_mapping.value(subject=logical_table_id, predicate=rdflib.Namespace(R2RML_NAMESPACE).sqlVersion)

    if table_name is None and sql_query is None:
        logger.error("Mapping does not define neither tableName nor sqlQuery")
        raise InvalidMappingError(
            "Mapping does not define neither tableName nor sqlQuery"
        )
    yarrrml_source = {}
    if table_name:
        yarrrml_source[YARRRML_TABLE] = table_name.value
    elif sql_query:
        yarrrml_source[YARRRML_QUERY] = sql_query.value

    if sql_version:
        yarrrml_source[YARRRML_QUERY_FORMULATION] = sql_version.toPython().replace(R2RML_NAMESPACE, '').lower()

    return yarrrml_source
