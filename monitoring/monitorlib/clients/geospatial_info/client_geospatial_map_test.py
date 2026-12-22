from datetime import UTC, datetime

import pytest
from implicitdict import StringBasedDateTime

from monitoring.monitorlib.clients.geospatial_info.client import GeospatialInfoError
from monitoring.monitorlib.clients.geospatial_info.client_geospatial_map import (
    GeospatialMapClient,
)
from monitoring.monitorlib.clients.geospatial_info.data_sources import (
    GeospatialDataFormat,
    GeospatialDataSnapshot,
    GeospatialDataSourceDefinition,
    GeospatialDataSourceState,
    GeospatialHttpsSource,
    GeospatialInlineSource,
    GeospatialInterfaceStatus,
)
from monitoring.monitorlib.clients.geospatial_info.querying import (
    ED269Filter,
    ED269Restriction,
    ED318AuthorityPurpose,
    ED318Filter,
    ED318ZoneReason,
    ED318ZoneType,
    ED318ZoneVariant,
    GeospatialFeatureCheck,
    GeospatialFeatureFilter,
    GeospatialPosition,
    OperationalImpact,
    SelectionOutcome,
)
from monitoring.monitorlib.fetch import (
    Query,
    QueryType,
    RequestDescription,
    ResponseDescription,
)
from monitoring.monitorlib.geo import (
    Altitude,
    AltitudeDatum,
    DistanceUnits,
    LatLngPoint,
)
from monitoring.monitorlib.infrastructure import utm_client_session_factory
from monitoring.uss_qualifier.configurations.configuration import ParticipantID


@pytest.fixture
def client():
    return GeospatialMapClient(
        utm_client_session_factory.get_session(prefix_url="/"),
        ParticipantID("uss1"),
    )


def build_query_response(code: int, data):
    return Query(
        request=RequestDescription(
            method=None,
            url=None,
            initiated_at=StringBasedDateTime(datetime.fromtimestamp(0, tz=UTC)),
        ),
        response=ResponseDescription(elapsed_s=0, reported=None, code=code, json=data),
    )


def test_get_status_nominal(mocker, client):
    mock_query = mocker.patch(
        "monitoring.monitorlib.clients.geospatial_info.client_geospatial_map.query_and_describe",
        return_value=build_query_response(
            200,
            {
                "status": "Ready",
                "api_name": "Geospatial Map Provider Automated Testing Interface",
                "api_version": "v0.3.0",
            },
        ),
    )

    resp = client.get_status()
    assert resp.status == GeospatialInterfaceStatus.Ready
    assert resp.api_name == "Geospatial Map Provider Automated Testing Interface"
    assert resp.api_version == "v0.3.0"
    assert len(resp.queries) == 1
    assert mock_query.call_args.kwargs["query_type"] == (
        QueryType.InterUSSGeospatialMapV1GetStatus
    )
    assert mock_query.call_args.kwargs["scope"] == (
        "interuss.geospatial_map.direct_automated_test"
    )


def test_get_status_non_200(mocker, client):
    mocker.patch(
        "monitoring.monitorlib.clients.geospatial_info.client_geospatial_map.query_and_describe",
        return_value=build_query_response(404, None),
    )
    with pytest.raises(GeospatialInfoError, match="status 404 rather than 200"):
        client.get_status()


def test_list_geospatial_data_sources_nominal(mocker, client):
    mocker.patch(
        "monitoring.monitorlib.clients.geospatial_info.client_geospatial_map.query_and_describe",
        return_value=build_query_response(
            200,
            {
                "data_sources": [
                    {"id": "03e5572a-f733-49af-bc14-8a18bd53ee39", "status": "Ready"},
                    {
                        "id": "11111111-1111-4111-8111-111111111111",
                        "status": "Rejected",
                        "message": "Invalid schema",
                    },
                ]
            },
        ),
    )

    resp = client.list_geospatial_data_sources()
    assert len(resp.data_sources) == 2
    assert resp.data_sources[0].status == GeospatialDataSourceState.Ready
    assert resp.data_sources[1].status == GeospatialDataSourceState.Rejected
    assert resp.data_sources[1].message == "Invalid schema"


def test_put_geospatial_data_source_https_ed318(mocker, client):
    ds_id = "03e5572a-f733-49af-bc14-8a18bd53ee39"
    mock_query = mocker.patch(
        "monitoring.monitorlib.clients.geospatial_info.client_geospatial_map.query_and_describe",
        return_value=build_query_response(
            200,
            {"data_source": {"id": ds_id, "status": "Ready"}},
        ),
    )

    definition = GeospatialDataSourceDefinition(
        https_source=GeospatialHttpsSource(
            url="https://caa.example.com/ed318.json",
            format=GeospatialDataFormat.ED_318,
        )
    )
    resp = client.put_geospatial_data_source(ds_id, definition)
    assert resp.data_source is not None
    assert resp.data_source.id == ds_id
    assert resp.data_source.status == GeospatialDataSourceState.Ready

    call_kwargs = mock_query.call_args.kwargs
    assert call_kwargs["verb"] == "PUT"
    assert call_kwargs["url"] == f"/geospatial_data_sources/{ds_id}"
    assert call_kwargs["query_type"] == (
        QueryType.InterUSSGeospatialMapV1PutGeospatialDataSource
    )
    assert (
        call_kwargs["json"]["https_source"]["url"]
        == "https://caa.example.com/ed318.json"
    )
    assert call_kwargs["json"]["https_source"]["format"] == "ED-318"


def test_put_geospatial_data_source_inline_snapshots(mocker, client):
    ds_id = "03e5572a-f733-49af-bc14-8a18bd53ee39"
    mock_query = mocker.patch(
        "monitoring.monitorlib.clients.geospatial_info.client_geospatial_map.query_and_describe",
        return_value=build_query_response(
            200,
            {"data_source": {"id": ds_id, "status": "Activating"}},
        ),
    )

    ed318_payload = {
        "type": "FeatureCollection",
        "metadata": {"issued": "2026-01-01T00:00:00Z"},
        "features": [],
    }
    definition = GeospatialDataSourceDefinition(
        inline_source=GeospatialInlineSource(
            snapshots=[
                GeospatialDataSnapshot(
                    ed269_geozones={"title": "Initial", "features": []},
                ),
                GeospatialDataSnapshot(
                    valid_after=StringBasedDateTime("2026-06-01T12:00:00Z"),
                    ed318_featurecollection=ed318_payload,
                ),
            ]
        )
    )
    resp = client.put_geospatial_data_source(ds_id, definition)
    assert resp.data_source is not None
    assert resp.data_source.status == GeospatialDataSourceState.Activating

    sent_snapshots = mock_query.call_args.kwargs["json"]["inline_source"]["snapshots"]
    assert len(sent_snapshots) == 2
    assert "valid_after" not in sent_snapshots[0]
    assert sent_snapshots[0]["ed269_geozones"]["title"] == "Initial"
    assert sent_snapshots[1]["valid_after"]["value"] == "2026-06-01T12:00:00Z"
    assert sent_snapshots[1]["ed318_featurecollection"] == ed318_payload


def test_get_geospatial_data_source_status_404(mocker, client):
    ds_id = "03e5572a-f733-49af-bc14-8a18bd53ee39"
    mocker.patch(
        "monitoring.monitorlib.clients.geospatial_info.client_geospatial_map.query_and_describe",
        return_value=build_query_response(404, None),
    )

    resp = client.get_geospatial_data_source_status(ds_id)
    assert resp.data_source is None
    assert len(resp.queries) == 1


def test_delete_geospatial_data_source_nominal(mocker, client):
    ds_id = "03e5572a-f733-49af-bc14-8a18bd53ee39"
    mock_query = mocker.patch(
        "monitoring.monitorlib.clients.geospatial_info.client_geospatial_map.query_and_describe",
        return_value=build_query_response(
            200,
            {"data_source": {"id": ds_id, "status": "Deactivated"}},
        ),
    )

    resp = client.delete_geospatial_data_source(ds_id)
    assert resp.data_source is not None
    assert resp.data_source.status == GeospatialDataSourceState.Deactivated
    assert mock_query.call_args.kwargs["verb"] == "DELETE"
    assert mock_query.call_args.kwargs["query_type"] == (
        QueryType.InterUSSGeospatialMapV1DeleteGeospatialDataSource
    )


def test_query_geospatial_features_ed269_and_ed318_filters(mocker, client):
    mock_query = mocker.patch(
        "monitoring.monitorlib.clients.geospatial_info.client_geospatial_map.query_and_describe",
        return_value=build_query_response(
            200,
            {"results": [{"features_selection_outcome": "Present"}]},
        ),
    )

    check = GeospatialFeatureCheck(
        filter_sets=[
            GeospatialFeatureFilter(
                position=GeospatialPosition(
                    location=LatLngPoint(lat=46.5, lng=7.5),
                    altitude=Altitude(
                        value=100,
                        reference=AltitudeDatum.W84,
                        units=DistanceUnits.M,
                    ),
                ),
                after=StringBasedDateTime("2026-01-01T00:00:00Z"),
                before=StringBasedDateTime("2026-01-02T00:00:00Z"),
                restriction_source="TestRegulator",
                operation_rule_set="OpenCategory",
                resulting_operational_impact=OperationalImpact.Block,
                ed269=ED269Filter(
                    u_space_class="SPECIFIC",
                    acceptable_restrictions=[ED269Restriction.PROHIBITED],
                ),
                ed318=ED318Filter(
                    acceptable_types=[
                        ED318ZoneType.PROHIBITED,
                        ED318ZoneType.USPACE,
                    ],
                    acceptable_variants=[ED318ZoneVariant.COMMON],
                    acceptable_reasons=[ED318ZoneReason.AIR_TRAFFIC],
                    acceptable_authority_purposes=[ED318AuthorityPurpose.AUTHORIZATION],
                ),
            )
        ]
    )

    resp = client.query_geospatial_features([check])
    assert len(resp.results) == 1
    assert resp.results[0].features_selection_outcome == SelectionOutcome.Present

    sent_fs = mock_query.call_args.kwargs["json"]["checks"][0]["filter_sets"][0]
    assert sent_fs["position"]["location"] == {"lat": 46.5, "lng": 7.5}
    assert sent_fs["position"]["altitude"] == {
        "value": 100,
        "reference": "W84",
        "units": "M",
    }
    assert sent_fs["after"] == "2026-01-01T00:00:00Z"
    assert sent_fs["before"] == "2026-01-02T00:00:00Z"
    assert sent_fs["ed269"] == {
        "u_space_class": "SPECIFIC",
        "acceptable_restrictions": ["PROHIBITED"],
    }
    assert sent_fs["ed318"] == {
        "acceptable_types": ["PROHIBITED", "USPACE"],
        "acceptable_variants": ["COMMON"],
        "acceptable_reasons": ["AIR_TRAFFIC"],
        "acceptable_authority_purposes": ["AUTHORIZATION"],
    }
