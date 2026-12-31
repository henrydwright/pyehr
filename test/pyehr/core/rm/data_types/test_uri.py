import pytest

from pyehr.core.rm.data_types.uri import DVUri, DVEHRUri

def test_dv_uri_accepts_only_valid_uris():
    # all these should be OK
    u = DVUri("foo://example.com:8042/over/there?name=ferret#nose")
    u = DVUri("urn:example:animal:ferret:nose")
    # allow uris which contain characters not normally allowed (e.g. space)
    u = DVUri("https://example.com/page.php?query='hello world'")

    # these aren't URIs
    with pytest.raises(ValueError):
        u = DVUri("::::::")
    with pytest.raises(ValueError):
        u = DVUri("hello world!")
    with pytest.raises(ValueError):
        u = DVUri("")

# two test URIs taken directly from RFC 3986
@pytest.fixture(scope="module")
def t1():
    return DVUri("foo://example.com:8042/over/there?name=ferret#nose")

@pytest.fixture(scope="module")
def t2():
    return DVUri("urn:example:animal:ferret:nose")

def test_dv_uri_scheme(t1, t2):
    assert t1.scheme() == "foo"
    assert t2.scheme() == "urn"

def test_dv_uri_path(t1, t2):
    assert t1.path() == "/over/there"
    assert t2.path() == "example:animal:ferret:nose"

def test_dv_uri_fragment(t1, t2):
    assert t1.fragment_id() == "nose"
    assert t2.fragment_id() == ""

def test_dv_uri_query(t1, t2):
    assert t1.query() == "name=ferret"
    assert t2.query() == ""

def test_dv_ehr_uri_scheme_valid():
    # OK
    eu = DVEHRUri("ehr://system_id/ehr_id/top_level_structure_locator/path_inside_top_level_structure")
    # not OK
    with pytest.raises(ValueError):
        eu = DVEHRUri("foo://example.com:8042/over/there?name=ferret#nose")
