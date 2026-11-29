import json
import logging
import math
from uuid import uuid4

from flask import Blueprint, jsonify, make_response, request

from pyehr.core.its.aql import parse_aql
from pyehr.server.apps.rest.blueprints.shared import _create_error_response, _process_headers
from pyehr.server.change_control import VersionedStore
from pyehr.server.database import AQLNotSupportedError, IDatabaseEngine
from pyehr.server.security.auth import IPyehrAuthProvider

__all__ = ['create_query_blueprint']


def create_query_blueprint(auth: IPyehrAuthProvider, db: IDatabaseEngine, vs: VersionedStore):
    query_bp = Blueprint("query", __name__, url_prefix="/query")
    log = logging.getLogger("apps.rest.query")

    @query_bp.before_request
    def process_headers():
        _process_headers(log)

    def _bind_query_parameters(aql: str, parameters: dict[str, object]) -> str:
        def serialize_parameter(value: object, parameter_name: str) -> str:
            if value is None:
                return "null"
            if isinstance(value, bool):
                return "true" if value else "false"
            if isinstance(value, int):
                return str(value)
            if isinstance(value, float) and math.isfinite(value):
                return repr(value)
            if isinstance(value, str):
                return json.dumps(value)
            if isinstance(value, list):
                return "{" + ", ".join(serialize_parameter(item, parameter_name) for item in value) + "}"
            raise ValueError(f"Unsupported value for query parameter '{parameter_name}'")

        bound_query = []
        used_parameters = set()
        quote = None
        index = 0

        while index < len(aql):
            char = aql[index]
            if quote is not None:
                bound_query.append(char)
                if char == "\\" and index + 1 < len(aql):
                    index += 1
                    bound_query.append(aql[index])
                elif char == quote:
                    quote = None
                index += 1
                continue

            if char in ("'", '"'):
                quote = char
                bound_query.append(char)
                index += 1
                continue

            if char == "$" and index + 1 < len(aql) and (aql[index + 1].isalpha() or aql[index + 1] == "_"):
                end = index + 2
                while end < len(aql) and (aql[end].isalnum() or aql[end] == "_"):
                    end += 1
                parameter_name = aql[index + 1:end]
                if parameter_name not in parameters:
                    raise ValueError(f"Missing query parameter '{parameter_name}'")

                value = parameters[parameter_name]
                bound_query.append(serialize_parameter(value, parameter_name))
                used_parameters.add(parameter_name)
                index = end
                continue

            bound_query.append(char)
            index += 1

        unused_parameters = parameters.keys() - used_parameters
        if unused_parameters:
            raise ValueError(f"Unused query parameter(s): {', '.join(sorted(unused_parameters))}")
        return "".join(bound_query)

    def _execute_query(aql: str, parameters: object = None, include_href: bool = False):
        if not isinstance(aql, str) or not aql.strip():
            return _create_error_response("400 Bad Request: q must be a non-empty AQL query string", 400)
        if parameters is None:
            parameters = {}
        if not isinstance(parameters, dict) or not all(isinstance(key, str) for key in parameters):
            return _create_error_response("400 Bad Request: query_parameters must be a JSON object", 400)

        try:
            bound_query = _bind_query_parameters(aql, parameters)
            result = db.execute_aql_query(parse_aql(bound_query))
            result.q = parse_aql(aql)
        except ValueError as ex:
            return _create_error_response(f"400 Bad Request: Invalid AQL query or query parameters. {ex}", 400)
        except AQLNotSupportedError as ex:
            return _create_error_response(f"501 Not Implemented: AQL query execution is not supported. {ex}", 501)

        if include_href:
            result.meta.href = request.url

        response = make_response(jsonify(result.as_json()))
        response.status_code = 200
        response.headers["Content-Type"] = "application/json"
        response.headers["ETag"] = f'W/"{uuid4()}"'
        return response

    @query_bp.route("/aql", methods=["GET"])
    def execute_adhoc_query():
        query_parameters = {}
        for key, values in request.args.lists():
            if key not in {"q", "offset", "fetch", "ehr_id"}:
                if len(values) != 1:
                    return _create_error_response(f"400 Bad Request: Query parameter '{key}' was set more than once.", 400)
                query_parameters[key] = values[0]

        if request.args.get("ehr_id") is not None or request.headers.get("openehr-ehr-id") is not None:
            return _create_error_response("501 Not Implemented: EHR-scoped AQL queries are not supported", 501)

        if request.args.get("offset") is not None or request.args.get("fetch") is not None:
            return _create_error_response("501 Not Implemented: paging is not supported", 501)

        return _execute_query(
            request.args.get("q"),
            query_parameters,
            include_href=True,
        )

    @query_bp.route("/aql", methods=["POST"])
    def execute_adhoc_query_post():
        if request.mimetype != "application/json":
            return _create_error_response("415 Unsupported Media Type: Query execution requires application/json", 415)

        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            return _create_error_response("400 Bad Request: Request body must be a JSON object", 400)
        if request.args.get("ehr_id") is not None or request.headers.get("openehr-ehr-id") is not None:
            return _create_error_response("501 Not Implemented: EHR-scoped AQL queries are not supported", 501)

        if body.get("offset") is not None or body.get("fetch") is not None:
            return _create_error_response("501 Not Implemented: paging is not supported", 501)

        return _execute_query(
            body.get("q"),
            body.get("query_parameters")
        )

    @query_bp.route("/<path:qualified_query_name>", methods=["GET"])
    def execute_stored_query(qualified_query_name: str):
        return _stored_query_not_implemented()

    @query_bp.route("/<path:qualified_query_name>", methods=["POST"])
    def execute_stored_query_post(qualified_query_name: str):
        return _stored_query_not_implemented()

    @query_bp.route("/<path:qualified_query_name>/<version>", methods=["GET"])
    def execute_stored_query_version(qualified_query_name: str, version: str):
        return _stored_query_not_implemented()

    @query_bp.route("/<path:qualified_query_name>/<version>", methods=["POST"])
    def execute_stored_query_version_post(qualified_query_name: str, version: str):
        return _stored_query_not_implemented()

    def _stored_query_not_implemented():
        return _create_error_response("501 Not Implemented: Stored AQL query execution is not supported", 501)

    return query_bp
