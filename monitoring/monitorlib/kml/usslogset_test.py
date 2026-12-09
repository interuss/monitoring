import base64
import json

from implicitdict import ImplicitDict
from lxml import etree
from uas_standards.astm.f3548.v21.api import USSLogSet

from monitoring.monitorlib.kml.usslogset import render_usslogsets_kml

DSS = "https://dss.example.com/dss/v1"
USS1 = "https://uss1.example.com"
USS2 = "https://uss2.example.com"
T0 = "2026-01-01T00:00:00Z"
T1 = "2026-01-01T00:10:00Z"
T2 = "2026-01-01T00:20:00Z"
T_END = "2026-01-01T01:00:00Z"
KML_NS = {"kml": "http://www.opengis.net/kml/2.2"}


def _time(value: str) -> dict:
    return {"value": value, "format": "RFC3339"}


def _volume() -> dict:
    return {
        "volume": {
            "outline_polygon": {
                "vertices": [
                    {"lat": 0, "lng": 0},
                    {"lat": 0, "lng": 0.01},
                    {"lat": 0.01, "lng": 0.01},
                ]
            },
            "altitude_lower": {"value": 0, "reference": "W84", "units": "M"},
            "altitude_upper": {"value": 100, "reference": "W84", "units": "M"},
        },
        "time_start": _time(T0),
        "time_end": _time(T_END),
    }


def _ref(version: int, ovn: str, state: str) -> dict:
    return {
        "id": "oi1",
        "manager": "uss1",
        "uss_availability": "Unknown",
        "version": version,
        "state": state,
        "ovn": ovn,
        "time_start": _time(T0),
        "time_end": _time(T_END),
        "uss_base_url": USS1,
        "subscription_id": "sub1",
    }


def _b64(body: dict) -> str:
    return base64.b64encode(json.dumps(body).encode("utf-8")).decode("utf-8")


def _record(
    method: str,
    url: str,
    t: str,
    request_body: dict | None = None,
    response_body: dict | None = None,
    role: str = "Client",
) -> dict:
    record = {
        "url": url,
        "method": method,
        "recorder_role": role,
        "request_time": _time(t),
        "response_time": _time(t),
        "response_code": 200,
    }
    if request_body is not None:
        record["request_body"] = _b64(request_body)
    if response_body is not None:
        record["response_body"] = _b64(response_body)
    return record


def _folder_names(element) -> list[str]:
    return [
        f.findtext("kml:name", namespaces=KML_NS)
        for f in element.findall("kml:Folder", KML_NS)
    ]


def test_render_usslogsets_kml():
    create = _record(
        "PUT",
        f"{DSS}/operational_intent_references/oi1",
        T0,
        request_body={
            "extents": [_volume()],
            "state": "Accepted",
            "uss_base_url": USS1,
        },
        response_body={"operational_intent_reference": _ref(1, "ovn1", "Accepted")},
    )
    notification = {
        "operational_intent_id": "oi1",
        "operational_intent": {
            "reference": _ref(1, "ovn1", "Accepted"),
            "details": {"volumes": [_volume()]},
        },
        "subscriptions": [],
    }
    notify_client = _record(
        "POST", f"{USS2}/uss/v1/operational_intents", T0, request_body=notification
    )
    notify_server = _record(
        "POST",
        f"{USS2}/uss/v1/operational_intents",
        T0,
        request_body=notification,
        role="Server",
    )
    update = _record(
        "PUT",
        f"{DSS}/operational_intent_references/oi1/ovn1",
        T1,
        request_body={
            "extents": [_volume()],
            "state": "Activated",
            "uss_base_url": USS1,
        },
        response_body={"operational_intent_reference": _ref(2, "ovn2", "Activated")},
    )
    delete = _record(
        "DELETE",
        f"{DSS}/operational_intent_references/oi1/ovn2",
        T2,
        response_body={"operational_intent_reference": _ref(2, "ovn2", "Activated")},
    )

    uss1 = ImplicitDict.parse(
        {"messages": [create, notify_client, update, delete]}, USSLogSet
    )
    uss2 = ImplicitDict.parse({"messages": [notify_server]}, USSLogSet)

    root = etree.fromstring(render_usslogsets_kml([uss1, uss2]).encode("utf-8"))
    doc = root.find("kml:Document", KML_NS)
    assert doc is not None
    assert _folder_names(doc) == ["OperationalIntent"]
    oi_folder = doc.find("kml:Folder", KML_NS)
    assert oi_folder is not None
    assert _folder_names(oi_folder) == ["uss1 oi1"]
    assert _folder_names(oi_folder.find("kml:Folder", KML_NS)) == [
        "v1 (ovn1)",
        "v2 (ovn2)",
    ]
