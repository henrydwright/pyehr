from typing import Optional
from urllib.parse import quote

import requests

from pyehr.client import OpenEHRBaseRestClient, OpenEHRRestClientResponse
from pyehr.client.exceptions import (
    OpenEHRRestBadRequestError,
    OpenEHRRestObjectNotFoundError,
    OpenEHRRestOperationError,
)
from pyehr.core.base.foundation_types.time import ISODateTime
from pyehr.core.its.aql import AQLResultSet, AQLResultSetMetadata, parse_aql
from pyehr.core.its.aql.query import AQLQuery

__all__ = ['OpenEHRQueryRestClient']


class OpenEHRQueryRestClient(OpenEHRBaseRestClient):
    """Client for Query API operations defined by openEHR ITS-REST 1.1.0."""

    def _query_headers(self, ehr_id: Optional[str] = None) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if ehr_id is not None:
            headers["openehr-ehr-id"] = ehr_id
        return self._build_headers(headers)

    def _parse_server_response(
        self,
        result: requests.Response,
        aql_query: Optional[AQLQuery] = None,
    ) -> OpenEHRRestClientResponse[AQLResultSet]:
        if result.status_code != 200:
            if self.raise_exceptions_on_failure:
                if result.status_code == 400:
                    raise OpenEHRRestBadRequestError(
                        "Query request was invalid.", 400, result.text
                    )
                if result.status_code == 404:
                    raise OpenEHRRestObjectNotFoundError(
                        "Stored query or requested version does not exist.",
                        404,
                        result.text,
                    )
                raise OpenEHRRestOperationError(
                    f"Received status code '{result.status_code}' when executing query",
                    result.status_code,
                    result.text,
                )
            return OpenEHRRestClientResponse(None, result, self._get_metadata_from_result(result))

        payload = result.json()
        if not isinstance(payload, dict) or "rows" not in payload:
            raise ValueError("Query response must be a RESULT_SET object containing rows")
        meta = payload.get("meta") or {}
        if not isinstance(meta, dict):
            raise ValueError("RESULT_SET meta must be a JSON object")
        if aql_query is None:
            response_query = payload.get("q")
            if response_query is not None and not isinstance(response_query, str):
                raise ValueError("RESULT_SET q must be an AQL query string")
            aql_query = parse_aql(response_query) if response_query is not None else None

        result_set = AQLResultSet(
            q=aql_query,
            meta=AQLResultSetMetadata(
                href=meta.get("_href"),
                created=ISODateTime(meta["_created"]) if meta.get("_created") is not None else None,
                generator=meta.get("_generator"),
                executed_aql=meta.get("_executed_aql"),
                other_metadata=meta.get("_pyehr_other_metadata"),
            ),
            columns=[
                (column["name"], column.get("path", ""))
                for column in payload.get("columns", [])
            ],
            rows=payload["rows"],
            name=payload.get("name"),
        )
        return OpenEHRRestClientResponse(
            result_set, result, self._get_metadata_from_result(result)
        )

    @staticmethod
    def _prepare_get_request_query_parameters(
        query_parameters: Optional[dict[str, object]],
        reserved_parameters: set[str],
    ) -> dict[str, object]:
        params = dict(query_parameters or {})
        conflicting_parameters = params.keys() & reserved_parameters
        if conflicting_parameters:
            names = ", ".join(sorted(conflicting_parameters))
            raise ValueError(f"Query parameters cannot override reserved parameter(s): {names}")
        return params

    def execute_adhoc_query(
        self,
        aql_query: AQLQuery,
        query_parameters: Optional[dict[str, object]] = None,
        ehr_id: Optional[str] = None,
        offset: Optional[int] = None,
        fetch: Optional[int] = None,
    ) -> OpenEHRRestClientResponse[AQLResultSet]:
        """Execute ad-hoc AQL with GET on ``/query/aql``."""
        params = self._prepare_get_request_query_parameters(
            query_parameters, {"q", "ehr_id", "offset", "fetch"}
        )
        params["q"] = aql_query.as_aql()
        if ehr_id is not None:
            params["ehr_id"] = ehr_id
        if offset is not None:
            params["offset"] = offset
        if fetch is not None:
            params["fetch"] = fetch

        result = requests.get(
            url=self._url_from_base("/query/aql"),
            headers=self._query_headers(),
            params=params,
        )
        return self._parse_server_response(result, aql_query)

    def execute_adhoc_query_post(
        self,
        aql_query: AQLQuery,
        query_parameters: Optional[dict[str, object]] = None,
        ehr_id: Optional[str] = None,
        offset: Optional[int] = None,
        fetch: Optional[int] = None,
    ) -> OpenEHRRestClientResponse[AQLResultSet]:
        """Execute ad-hoc AQL with POST on ``/query/aql``."""
        body: dict[str, object] = {"q": aql_query.as_aql()}
        if query_parameters is not None:
            body["query_parameters"] = query_parameters
        if offset is not None:
            body["offset"] = offset
        if fetch is not None:
            body["fetch"] = fetch

        result = requests.post(
            url=self._url_from_base("/query/aql"),
            headers=self._query_headers(ehr_id),
            json=body,
        )
        return self._parse_server_response(result, aql_query)

    def execute_stored_query(
        self,
        qualified_query_name: str,
        query_parameters: Optional[dict[str, object]] = None,
        ehr_id: Optional[str] = None,
        offset: Optional[int] = None,
        fetch: Optional[int] = None,
    ) -> OpenEHRRestClientResponse[AQLResultSet]:
        """Execute the latest version of a stored AQL query with GET."""
        params = self._prepare_get_request_query_parameters(
            query_parameters, {"ehr_id", "offset", "fetch"}
        )
        if ehr_id is not None:
            params["ehr_id"] = ehr_id
        if offset is not None:
            params["offset"] = offset
        if fetch is not None:
            params["fetch"] = fetch

        result = requests.get(
            url=self._url_from_base(
                f"/query/{quote(qualified_query_name, safe=':')}"
            ),
            headers=self._query_headers(),
            params=params,
        )
        return self._parse_server_response(result)

    def execute_stored_query_post(
        self,
        qualified_query_name: str,
        offset: int,
        fetch: int,
        query_parameters: dict[str, object],
        ehr_id: Optional[str] = None,
    ) -> OpenEHRRestClientResponse[AQLResultSet]:
        """Execute the latest version of a stored AQL query with POST."""
        body = {
            "offset": offset,
            "fetch": fetch,
            "query_parameters": query_parameters,
        }
        result = requests.post(
            url=self._url_from_base(
                f"/query/{quote(qualified_query_name, safe=':')}"
            ),
            headers=self._query_headers(ehr_id),
            json=body,
        )
        return self._parse_server_response(result)

    def execute_stored_query_version(
        self,
        qualified_query_name: str,
        version: str,
        query_parameters: Optional[dict[str, object]] = None,
        ehr_id: Optional[str] = None,
        offset: Optional[int] = None,
        fetch: Optional[int] = None,
    ) -> OpenEHRRestClientResponse[AQLResultSet]:
        """Execute a specified version of a stored AQL query with GET."""
        params = self._prepare_get_request_query_parameters(
            query_parameters, {"ehr_id", "offset", "fetch"}
        )
        if ehr_id is not None:
            params["ehr_id"] = ehr_id
        if offset is not None:
            params["offset"] = offset
        if fetch is not None:
            params["fetch"] = fetch

        result = requests.get(
            url=self._url_from_base(
                f"/query/{quote(qualified_query_name, safe=':')}/{quote(version, safe='.')}"
            ),
            headers=self._query_headers(),
            params=params,
        )
        return self._parse_server_response(result)

    def execute_stored_query_version_post(
        self,
        qualified_query_name: str,
        version: str,
        offset: int,
        fetch: int,
        query_parameters: dict[str, object],
        ehr_id: Optional[str] = None,
    ) -> OpenEHRRestClientResponse[AQLResultSet]:
        """Execute a specified version of a stored AQL query with POST."""
        body = {
            "offset": offset,
            "fetch": fetch,
            "query_parameters": query_parameters,
        }
        result = requests.post(
            url=self._url_from_base(
                f"/query/{quote(qualified_query_name, safe=':')}/{quote(version, safe='.')}"
            ),
            headers=self._query_headers(ehr_id),
            json=body,
        )
        return self._parse_server_response(result)
