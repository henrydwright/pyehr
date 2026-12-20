import pytest
import json

from pyehr.core.its.json_tools import decode_json

from pyehr.core.base.base_types.identification import HierObjectID, ObjectRef, ObjectVersionID, GenericID, PartyRef
from pyehr.core.rm.common.archetyped import Archetyped, ArchetypeID
from pyehr.core.rm.common.generic import PartySelf
from pyehr.core.rm.data_types.text import DVText, DVUri
from pyehr.core.rm.data_types.quantity.date_time import DVDateTime
from pyehr.core.rm.ehr import EHR, EHRStatus
from pyehr.core.am.aom14.archetype import Archetype

def test_decode_json_base_object_version_id():
    j_ovid = {"_type": "OBJECT_VERSION_ID", "value": "154b1047-23aa-4d4d-8713-df848fd4d60a::net.example.ehr::1"}
    d = decode_json(j_ovid)
    assert d.is_equal(ObjectVersionID("154b1047-23aa-4d4d-8713-df848fd4d60a::net.example.ehr::1"))

def test_decode_json_base_object_ref():
    j_oref = {"_type": "OBJECT_REF", "id": {"_type": "HIER_OBJECT_ID", "value": "1826ea47-e98b-4779-b201-80db3af5de92"}, "namespace": "net.example.ehr", "type": "CONTRIBUTION"}
    d = decode_json(j_oref)
    assert d.is_equal(ObjectRef("net.example.ehr", "CONTRIBUTION", HierObjectID("1826ea47-e98b-4779-b201-80db3af5de92")))

def test_decode_json_base_hier_object_id():
    j_hid = {"_type": "HIER_OBJECT_ID", "value": "b6e8c15d-c376-4ebe-b140-5aafe9b13e06"}
    d = decode_json(j_hid)
    assert d.is_equal(HierObjectID("b6e8c15d-c376-4ebe-b140-5aafe9b13e06"))

def test_decode_json_rm_data_types_dv_text():
    j_txt = {"_type": "DV_TEXT", "value": "NICE guidance on 'Overweight and obesity management'", "hyperlink": {"_type": "DV_URI", "value": "https://www.nice.org.uk/guidance/ng246"}, "formatting": "plain_no_newlines"}
    d = decode_json(j_txt)
    assert d.is_equal(DVText("NICE guidance on 'Overweight and obesity management'", 
                   hyperlink=DVUri("https://www.nice.org.uk/guidance/ng246"),
                   formatting="plain_no_newlines"))
    
def test_decode_json_rm_data_types_dv_uri():
    j_uri = {"_type": "DV_URI", "value": "https://specifications.openehr.org/releases/ITS-JSON/development/components/RM/Release-1.1.0/Data_types/DV_URI.json"}
    d = decode_json(j_uri)
    assert d.is_equal(DVUri("https://specifications.openehr.org/releases/ITS-JSON/development/components/RM/Release-1.1.0/Data_types/DV_URI.json"))

def test_decode_json_rm_data_types_dv_datetime():
    j_dt = {"value": "2025-11-02T19:41:00Z", "_type": "DV_DATE_TIME"}
    d = decode_json(j_dt)
    assert d.is_equal(DVDateTime("2025-11-02T19:41:00Z"))

def test_decode_json_rm_common_party_self():
    j_ps = {"_type": "PARTY_SELF"}
    d = decode_json(j_ps)
    assert d.is_equal(PartySelf())

def test_decode_json_rm_ehr_ehr_refs_resolved():
    # this is the result of GET /ehr/{ehr_id} from an EHRBase system
    j_ehr = {"system_id": {"_type": "HIER_OBJECT_ID", "value": "local.ehrbase.org"}, "ehr_id": {"_type": "HIER_OBJECT_ID", "value": "b6e8c15d-c376-4ebe-b140-5aafe9b13e06"}, "ehr_status": {"uid": {"_type": "OBJECT_VERSION_ID", "value": "3fc55311-f4bc-44da-a123-1417ad35b09c::local.ehrbase.org::1"}, "archetype_node_id": "openEHR-EHR-EHR_STATUS.generic.v1", "name": {"_type": "DV_TEXT", "value": "EHR Status"}, "subject": {"_type": "PARTY_SELF"}, "is_queryable": True, "is_modifiable": True, "_type": "EHR_STATUS"}, "time_created": {"_type": "DV_DATE_TIME", "value": "2025-12-06T16:53:48.006423Z"}}
    d_lst = decode_json(j_ehr, target="EHR")
    es = EHRStatus(
        name=DVText("EHR Status"),
        archetype_node_id="openEHR-EHR-EHR_STATUS.generic.v1",
        uid=ObjectVersionID("3fc55311-f4bc-44da-a123-1417ad35b09c::local.ehrbase.org::1"),
        subject=PartySelf(),
        is_queryable=True,
        is_modifiable=True,
        archetype_details=Archetyped(archetype_id=ArchetypeID("openEHR-EHR-EHR_STATUS.generic.v1"), rm_version="1.1.0")
    )
    assert d_lst[0].is_equal(es)

    assert d_lst[1].is_equal(EHR(
        system_id=HierObjectID("local.ehrbase.org"),
        ehr_id=HierObjectID("b6e8c15d-c376-4ebe-b140-5aafe9b13e06"),
        ehr_status=ObjectRef("local", "VERSIONED_EHR_STATUS", HierObjectID("3fc55311-f4bc-44da-a123-1417ad35b09c")),
        ehr_access=ObjectRef("null", "VERSIONED_EHR_ACCESS", HierObjectID("00000000-0000-0000-0000-000000000000")),
        time_created=DVDateTime("2025-12-06T16:53:48.006423Z")
    ))

def test_decode_json_rm_ehr_ehr_no_type_on_archetyped():
    # this is the result of GET /ehr with an EHR_STATUS from pyehr
    j_ehr_type_issue = {"system_id": {"_type": "HIER_OBJECT_ID", "value": "local.ehrbase.org"}, "ehr_id": {"_type": "HIER_OBJECT_ID", "value": "d8a78850-b4f4-4248-97be-0b1b93be9854"}, "ehr_status": {"uid": {"_type": "OBJECT_VERSION_ID", "value": "25fc9cec-f5fb-4c86-b6f4-d7462f1c6591::local.ehrbase.org::1"}, "archetype_node_id": "openEHR-EHR-EHR_STATUS.generic.v1", "name": {"_type": "DV_TEXT", "value": "EHR Status"}, "archetype_details": {"archetype_id": {"value": "openEHR-EHR-EHR_STATUS.generic.v1"}, "rm_version": "1.1.0"}, "subject": {"_type": "PARTY_SELF", "external_ref": {"_type": "PARTY_REF", "namespace": "nhs_pds", "type": "PERSON", "id": {"_type": "GENERIC_ID", "value": "9449306621", "scheme": "nhs_number"}}}, "is_queryable": True, "is_modifiable": True, "_type": "EHR_STATUS"}, "time_created": {"_type": "DV_DATE_TIME", "value": "2026-01-01T17:53:34.631485Z"}}

    d_lst = decode_json(j_ehr_type_issue, target="EHR")
    es = EHRStatus(
        name=DVText("EHR Status"),
        archetype_node_id="openEHR-EHR-EHR_STATUS.generic.v1",
        uid=ObjectVersionID("25fc9cec-f5fb-4c86-b6f4-d7462f1c6591::local.ehrbase.org::1"),
        subject=PartySelf(external_ref=PartyRef("nhs_pds", "PERSON", GenericID("9449306621", "nhs_number"))),
        is_queryable=True,
        is_modifiable=True,
        archetype_details=Archetyped(archetype_id=ArchetypeID("openEHR-EHR-EHR_STATUS.generic.v1"), rm_version="1.1.0")
    )
    assert d_lst[0].is_equal(es)

    assert d_lst[1].is_equal(EHR(
        system_id=HierObjectID("local.ehrbase.org"),
        ehr_id=HierObjectID("d8a78850-b4f4-4248-97be-0b1b93be9854"),
        ehr_status=ObjectRef("local", "VERSIONED_EHR_STATUS", HierObjectID("25fc9cec-f5fb-4c86-b6f4-d7462f1c6591")),
        ehr_access=ObjectRef("null", "VERSIONED_EHR_ACCESS", HierObjectID("00000000-0000-0000-0000-000000000000")),
        time_created=DVDateTime("2026-01-01T17:53:34.631485Z")
    ))

def test_decode_json_am_archetype_parses_description_and_translations():
    with open("test/pyehr/core/its/blood_pressure.json") as js_file:
        # should load OK
        arch: Archetype = decode_json(json.loads(js_file.read()))
        assert arch.adl_version == "1.4"
        assert arch.uid.is_equal(HierObjectID("1811b084-29c0-4bec-bde3-c70b7a5bc28e"))
        assert isinstance(arch._translations, dict)
        assert arch.translations["fi"].author["organisation"] == "Tietoevry, Finland"
        assert arch.description.original_author["organisation"] == "Ocean Informatics"
        assert arch.ontology.term_definition("at0000", "en").items["text"] == "Blood pressure"

def test_decode_json_rm_ehr_ehr_status_rather_than_versioned_ehr_status():
    # result of GET with /ehr from EHRBase
    j_ehr_status_ref_issue = {"_type": "EHR", "system_id": {"_type": "HIER_OBJECT_ID", "value": "local.ehrbase.org"}, "ehr_id": {"_type": "HIER_OBJECT_ID", "value": "ac186902-5ac2-4e8e-9d29-9c5150814764"}, "ehr_status": {"_type": "OBJECT_REF", "namespace": "local", "type": "EHR_STATUS", "id": {"_type": "OBJECT_VERSION_ID", "value": "e67c53a4-de8b-49b7-8c22-4922baa4ba43::local.ehrbase.org::1"}}, "time_created": {"_type": "DV_DATE_TIME", "value": "2026-11-29T23:44:25.028138Z"}}

    e : EHR = decode_json(j_ehr_status_ref_issue)

    assert e.ehr_status.ref_type == "VERSIONED_EHR_STATUS"
    assert isinstance(e.ehr_status.id, HierObjectID)
    assert e.ehr_status.id.value == "e67c53a4-de8b-49b7-8c22-4922baa4ba43"
    assert e.ehr_status.namespace == "local"

    