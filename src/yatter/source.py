import rdflib

from .constants import *
from .errors import InvalidMappingError
from .rml.source_reader import get_core_logical_source as get_core_logical_source
from .rml.source_reader import read_source_options as read_source_options
from .vocabulary import turtle_term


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
