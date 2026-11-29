from unittest.mock import Mock

import pytest

from pyehr.client.query import OpenEHRQueryRestClient
from pyehr.core.its.aql import AQLResultSet, parse_aql


@pytest.fixture
def client():
    return OpenEHRQueryRestClient(
        "https://ehr.example/v1", raise_exceptions_on_failure=False
    )


@pytest.fixture
def result_response():
    response = Mock()
    response.status_code = 200
    response.headers = {"ETag": 'W/"result-id"'}
    response.json.return_value = {
        "meta": {
            "_created": "2026-11-29T21:00:00Z",
            "_generator": "test-server",
        },
        "q": "SELECT e/ehr_id/value FROM EHR e",
        "columns": [{"name": "#0", "path": "/ehr_id/value"}],
        "rows": [["ehr-1"]],
    }
    return response


@pytest.mark.parametrize(
    ("method_name", "verb", "expected_url"),
    [
        ("execute_adhoc_query", "get", "https://ehr.example/v1/query/aql"),
        ("execute_adhoc_query_post", "post", "https://ehr.example/v1/query/aql"),
        (
            "execute_stored_query",
            "get",
            "https://ehr.example/v1/query/org.example::compositions",
        ),
        (
            "execute_stored_query_post",
            "post",
            "https://ehr.example/v1/query/org.example::compositions",
        ),
        (
            "execute_stored_query_version",
            "get",
            "https://ehr.example/v1/query/org.example::compositions/1.2",
        ),
        (
            "execute_stored_query_version_post",
            "post",
            "https://ehr.example/v1/query/org.example::compositions/1.2",
        ),
    ],
)
def test_query_methods_decode_aql_result_set(
    client, result_response, monkeypatch, method_name, verb, expected_url
):
    request_mock = Mock(return_value=result_response)
    monkeypatch.setattr(f"pyehr.client.query.requests.{verb}", request_mock)
    aql_query = parse_aql("SELECT e/ehr_id/value FROM EHR e")

    if method_name == "execute_adhoc_query":
        response = client.execute_adhoc_query(aql_query)
    elif method_name == "execute_adhoc_query_post":
        response = client.execute_adhoc_query_post(aql_query)
    elif method_name == "execute_stored_query":
        response = client.execute_stored_query("org.example::compositions")
    elif method_name == "execute_stored_query_post":
        response = client.execute_stored_query_post(
            "org.example::compositions", 0, 10, {}
        )
    elif method_name == "execute_stored_query_version":
        response = client.execute_stored_query_version(
            "org.example::compositions", "1.2"
        )
    else:
        response = client.execute_stored_query_version_post(
            "org.example::compositions", "1.2", 0, 10, {}
        )

    assert request_mock.call_args.kwargs["url"] == expected_url
    assert isinstance(response.pyehr_obj, AQLResultSet)
    assert response.pyehr_obj.rows == [["ehr-1"]]
    assert response.pyehr_obj.columns == [("#0", "/ehr_id/value")]
    assert response.pyehr_obj.meta.generator == "test-server"
    assert response.pyehr_obj.q is not None
    assert response.metadata.etag == 'W/"result-id"'


def test_stored_query_result_allows_missing_optional_aql(client, monkeypatch):
    result_response = Mock()
    result_response.status_code = 200
    result_response.headers = {}
    result_response.json.return_value = {"rows": [["ehr-1"]]}
    monkeypatch.setattr(
        "pyehr.client.query.requests.get", Mock(return_value=result_response)
    )

    response = client.execute_stored_query("org.example::compositions")

    assert isinstance(response.pyehr_obj, AQLResultSet)
    assert response.pyehr_obj.q is None
    assert response.pyehr_obj.as_json()["rows"] == [["ehr-1"]]
    assert "q" not in response.pyehr_obj.as_json()


def test_query_response_keeps_http_error_when_exceptions_disabled(client, monkeypatch):
    result_response = Mock()
    result_response.status_code = 404
    result_response.headers = {}
    result_response.text = "missing query"
    monkeypatch.setattr(
        "pyehr.client.query.requests.get", Mock(return_value=result_response)
    )

    response = client.execute_stored_query("missing-query")

    assert response.pyehr_obj is None
    assert response.inner_response is result_response
