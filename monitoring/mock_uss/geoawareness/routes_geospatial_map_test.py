import uuid
from unittest.mock import Mock, patch

import pytest
from uas_standards.interuss.automated_testing.geospatial_map.v1.constants import Scope

from monitoring.mock_uss.app import webapp
from monitoring.mock_uss.geoawareness.routes_geospatial_map import geospatial_map_db
from monitoring.monitorlib.auth import NoAuth

MINIMAL_ED269_DATASET = {
    "title": "Test ED-269",
    "features": [],
}

MINIMAL_ED318_DATASET = {
    "type": "FeatureCollection",
    "name": "Test ED-318",
    "metadata": {
        "issued": "2026-01-01T00:00:00Z",
    },
    "features": [],
}


@pytest.fixture()
def app():
    webapp.config.update({"TESTING": True})
    with geospatial_map_db.transact() as tx:
        tx.value.sources.clear()
    yield webapp
    with geospatial_map_db.transact() as tx:
        tx.value.sources.clear()


@pytest.fixture()
def client(app):
    return app.test_client()


def _auth_headers(scopes: list[str]) -> dict:
    token = NoAuth().issue_token("localhost", scopes)
    return {"headers": {"Authorization": f"Bearer {token}"}}


def test_status_requires_auth_and_returns_v030(client):
    assert client.get("/geospatial_map/v1/status").status_code == 401

    resp = client.get(
        "/geospatial_map/v1/status",
        **_auth_headers([Scope.DirectAutomatedTest]),
    )
    assert resp.status_code == 200
    assert resp.json["status"] == "Ready"
    assert resp.json["api_version"] == "v0.3.0"


def test_inline_data_source_lifecycle_ed269_and_ed318(client):
    opts = _auth_headers([Scope.DirectAutomatedTest])
    ds_id = str(uuid.uuid4())

    put_resp = client.put(
        f"/geospatial_map/v1/geospatial_data_sources/{ds_id}",
        json={
            "inline_source": {
                "snapshots": [
                    {"ed269_geozones": MINIMAL_ED269_DATASET},
                    {
                        "valid_after": {
                            "value": "2026-06-01T00:00:00Z",
                            "format": "RFC3339",
                        },
                        "ed318_featurecollection": MINIMAL_ED318_DATASET,
                    },
                ]
            }
        },
        **opts,
    )
    assert put_resp.status_code == 200
    assert put_resp.json["data_source"]["id"] == ds_id
    assert put_resp.json["data_source"]["status"] == "Ready"

    # Duplicate ID returns 409
    dup_resp = client.put(
        f"/geospatial_map/v1/geospatial_data_sources/{ds_id}",
        json={
            "inline_source": {"snapshots": [{"ed269_geozones": MINIMAL_ED269_DATASET}]}
        },
        **opts,
    )
    assert dup_resp.status_code == 409

    # List contains the source
    list_resp = client.get("/geospatial_map/v1/geospatial_data_sources", **opts)
    assert list_resp.status_code == 200
    assert [ds["id"] for ds in list_resp.json["data_sources"]] == [ds_id]

    # Get status returns Ready
    get_resp = client.get(f"/geospatial_map/v1/geospatial_data_sources/{ds_id}", **opts)
    assert get_resp.status_code == 200
    assert get_resp.json["data_source"]["status"] == "Ready"

    # Delete returns Deactivated and subsequent GET returns 404
    del_resp = client.delete(
        f"/geospatial_map/v1/geospatial_data_sources/{ds_id}", **opts
    )
    assert del_resp.status_code == 200
    assert del_resp.json["data_source"]["status"] == "Deactivated"

    assert (
        client.get(
            f"/geospatial_map/v1/geospatial_data_sources/{ds_id}", **opts
        ).status_code
        == 404
    )


def test_put_data_source_validation_errors(client):
    opts = _auth_headers([Scope.DirectAutomatedTest])

    # Neither https_source nor inline_source -> 400
    resp = client.put(
        f"/geospatial_map/v1/geospatial_data_sources/{uuid.uuid4()}",
        json={},
        **opts,
    )
    assert resp.status_code == 400

    # Both https_source and inline_source -> 400
    resp = client.put(
        f"/geospatial_map/v1/geospatial_data_sources/{uuid.uuid4()}",
        json={
            "https_source": {"url": "https://example.com/a.json", "format": "ED-269"},
            "inline_source": {"snapshots": [{"ed269_geozones": MINIMAL_ED269_DATASET}]},
        },
        **opts,
    )
    assert resp.status_code == 400

    # Snapshot with neither payload -> 400
    resp = client.put(
        f"/geospatial_map/v1/geospatial_data_sources/{uuid.uuid4()}",
        json={"inline_source": {"snapshots": [{}]}},
        **opts,
    )
    assert resp.status_code == 400

    # Snapshot with both payloads -> 400
    resp = client.put(
        f"/geospatial_map/v1/geospatial_data_sources/{uuid.uuid4()}",
        json={
            "inline_source": {
                "snapshots": [
                    {
                        "ed269_geozones": MINIMAL_ED269_DATASET,
                        "ed318_featurecollection": MINIMAL_ED318_DATASET,
                    }
                ]
            }
        },
        **opts,
    )
    assert resp.status_code == 400


def test_https_ed318_data_source(client):
    opts = _auth_headers([Scope.DirectAutomatedTest])
    ds_id = str(uuid.uuid4())

    mock_resp = Mock()
    mock_resp.json.return_value = MINIMAL_ED318_DATASET
    mock_resp.raise_for_status.return_value = None
    with patch(
        "monitoring.mock_uss.geoawareness.routes_geospatial_map.requests.get",
        return_value=mock_resp,
    ):
        resp = client.put(
            f"/geospatial_map/v1/geospatial_data_sources/{ds_id}",
            json={
                "https_source": {
                    "url": "https://caa.example.com/ed318.json",
                    "format": "ED-318",
                }
            },
            **opts,
        )
    assert resp.status_code == 200
    assert resp.json["data_source"]["status"] == "Ready"


def test_query_geospatial_map_with_ed318_filters(client):
    opts = _auth_headers([Scope.Query])
    resp = client.post(
        "/geospatial_map/v1/map/queries",
        json={
            "checks": [
                {
                    "filter_sets": [
                        {
                            "ed318": {
                                "acceptable_types": ["PROHIBITED", "USPACE"],
                                "acceptable_variants": ["COMMON"],
                                "acceptable_reasons": ["AIR_TRAFFIC"],
                                "acceptable_authority_purposes": ["AUTHORIZATION"],
                            }
                        }
                    ]
                }
            ]
        },
        **opts,
    )
    assert resp.status_code == 200
    assert resp.json["results"] == [{"features_selection_outcome": "Present"}]
