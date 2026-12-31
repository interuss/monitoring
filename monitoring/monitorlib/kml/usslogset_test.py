import base64
import json
from datetime import datetime

import pytest
from implicitdict import ImplicitDict
from loguru import logger
from lxml import etree
from uas_standards.astm.f3548.v21.api import USSLogSet

from monitoring.monitorlib.kml.historical import render_historical_volumes_collections
from monitoring.monitorlib.kml.usslogset import (
    collect_usslogsets_historical_volumes,
    render_usslogsets_kml,
)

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


# This test is AI-generated and has not been closely inspected by a human.
def test_render_usslogsets_kml():
    extent = _volume()
    extent["volume"]["outline_polygon"]["vertices"].append({"lat": 0.01, "lng": 0})
    create = _record(
        "PUT",
        f"{DSS}/operational_intent_references/oi1",
        T0,
        request_body={
            "extents": [extent],
            "state": "Accepted",
            "uss_base_url": USS1,
        },
        response_body={"operational_intent_reference": _ref(1, "ovn1", "Accepted")},
    )
    dss_response_time = "2026-01-01T00:01:00Z"
    create["response_time"] = _time(dss_response_time)
    detail_time = "2026-01-01T00:02:00Z"
    notification = {
        "operational_intent_id": "oi1",
        "operational_intent": {
            "reference": _ref(1, "ovn1", "Accepted"),
            "details": {"volumes": [_volume()]},
        },
        "subscriptions": [],
    }
    notify_client = _record(
        "POST",
        f"{USS2}/uss/v1/operational_intents",
        detail_time,
        request_body=notification,
    )
    notify_server = _record(
        "POST",
        f"{USS2}/uss/v1/operational_intents",
        detail_time,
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

    history = collect_usslogsets_historical_volumes([uss1, uss2])
    assert len(history) == 3
    assert history[0].active_at == datetime.fromisoformat(dss_response_time)
    volume = history[0].volumes[0]
    polygon = volume.volume.outline_polygon
    assert polygon is not None
    assert len(polygon.vertices) == 3
    kml_text = render_usslogsets_kml([uss1, uss2])
    assert render_historical_volumes_collections(history) == kml_text
    assert volume.time_start is not None
    assert volume.time_end is not None
    assert volume.time_start.datetime == datetime.fromisoformat(T0)
    assert volume.time_end.datetime == datetime.fromisoformat(T_END)
    root = etree.fromstring(kml_text.encode("utf-8"))
    doc = root.find("kml:Document", KML_NS)
    assert doc is not None
    assert _folder_names(doc) == ["OperationalIntent"]
    oi_folder = doc.find("kml:Folder", KML_NS)
    assert oi_folder is not None
    assert _folder_names(oi_folder) == ["uss1 oi1"]
    assert _folder_names(oi_folder.find("kml:Folder", KML_NS)) == [
        "v1 (ovn1)",
        "v2 (ovn2) (DSS reference)",
    ]


# This test is AI-generated and has not been closely inspected by a human.
@pytest.mark.parametrize(
    ("shifted_end", "shifted_altitude", "inconsistent"),
    [
        ("2026-01-01T01:00:00.000999Z", 100.009, False),
        ("2026-01-01T01:00:00.001Z", 100, True),
        (T_END, 100.011, True),
    ],
)
def test_collect_conflicting_operational_intent_details(
    shifted_end: str, shifted_altitude: float, inconsistent: bool
):
    ref = _ref(1, "ovn1", "Accepted")
    dss = _record(
        "PUT",
        f"{DSS}/operational_intent_references/oi1",
        T0,
        request_body={
            "extents": [_volume()],
            "state": "Accepted",
            "uss_base_url": USS1,
        },
        response_body={"operational_intent_reference": ref},
    )
    notify = _record(
        "POST",
        f"{USS2}/uss/v1/operational_intents",
        T1,
        request_body={
            "operational_intent_id": "oi1",
            "operational_intent": {
                "reference": ref,
                "details": {"volumes": [_volume()]},
            },
            "subscriptions": [],
        },
    )
    retrieved_volume = _volume()
    retrieved_volume["volume"]["altitude_upper"]["value"] = shifted_altitude
    retrieved_volume["time_end"] = _time(shifted_end)
    get = _record(
        "GET",
        f"{USS1}/uss/v1/operational_intents/oi1",
        T2,
        response_body={
            "operational_intent": {
                "reference": ref,
                "details": {"off_nominal_volumes": [retrieved_volume]},
            }
        },
    )
    logs = ImplicitDict.parse({"messages": [get, notify, dss]}, USSLogSet)
    warnings = []
    sink = logger.add(warnings.append, level="WARNING")
    try:
        history = collect_usslogsets_historical_volumes([logs])
    finally:
        logger.remove(sink)
    if inconsistent:
        assert len(warnings) == 1
        assert (
            "Inconsistent operational intent details for uss1 oi1 v1 (ovn1)"
            in warnings[0]
        )
        assert [hvc.version for hvc in history] == [
            "v1 (ovn1) (DSS)",
            "v1 (ovn1) (uss1 POST 2026-01-01T00:10:00+00:00)",
            "v1 (ovn1) (uss1.example.com GET 2026-01-01T00:20:00+00:00)",
        ]
        assert [hvc.active_at for hvc in history] == [
            datetime.fromisoformat(t) for t in (T0, T1, T2)
        ]
        time_end = history[-1].volumes[0].time_end
        assert time_end is not None
        assert time_end.datetime == datetime.fromisoformat(shifted_end)
    else:
        assert not warnings
        assert [hvc.version for hvc in history] == ["v1 (ovn1)"]
        assert history[0].active_at == datetime.fromisoformat(T0)
