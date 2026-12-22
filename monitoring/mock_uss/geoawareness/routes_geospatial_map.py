import json

import flask
import requests
from implicitdict import ImplicitDict, Optional
from uas_standards.eurocae_ed269 import ED269Schema
from uas_standards.eurocae_ed318 import ED318Schema
from uas_standards.interuss.automated_testing.geospatial_map.v1.api import (
    API_VERSION,
    OPERATIONS,
    CreateGeospatialDataSourceRequest,
    GeospatialDataSourceResponse,
    GeospatialDataSourceStatus,
    GeospatialDataSourceStatusStatus,
    GeospatialFormat,
    GeospatialMapCheckResult,
    GeospatialMapCheckResultFeaturesSelectionOutcome,
    GeospatialMapQueryReply,
    GeospatialMapQueryRequest,
    ListGeospatialDataSourcesResponse,
    OperationID,
    StatusResponse,
    StatusResponseStatus,
)
from uas_standards.interuss.automated_testing.geospatial_map.v1.constants import Scope

from monitoring.mock_uss.app import webapp
from monitoring.mock_uss.auth import requires_scope
from monitoring.monitorlib.multiprocessing import SynchronizedValue

API_NAME = "Geospatial Map Provider Automated Testing Interface"


class GeospatialMapDataSourceRecord(ImplicitDict):
    id: str
    definition: CreateGeospatialDataSourceRequest
    status: GeospatialDataSourceStatusStatus
    message: Optional[str] = None

    def to_status(self) -> GeospatialDataSourceStatus:
        if self.message is not None:
            return GeospatialDataSourceStatus(
                id=self.id, status=self.status, message=self.message
            )
        return GeospatialDataSourceStatus(id=self.id, status=self.status)


class GeospatialMapDatabase(ImplicitDict):
    """Simple pseudo-database tracking geospatial_map v1 data sources."""

    sources: dict[str, GeospatialMapDataSourceRecord] = {}


geospatial_map_db = SynchronizedValue[GeospatialMapDatabase](
    GeospatialMapDatabase(),
    decoder=lambda b: ImplicitDict.parse(
        json.loads(b.decode("utf-8")), GeospatialMapDatabase
    ),
)


def geospatial_map_route(op_id: OperationID):
    op = OPERATIONS[op_id]
    flask_url = op.path.replace("{", "<").replace("}", ">")
    return webapp.route("/geospatial_map/v1" + flask_url, methods=[op.verb])


@geospatial_map_route(OperationID.GetStatus)
@requires_scope(Scope.DirectAutomatedTest)
def geospatial_map_status():
    return StatusResponse(
        status=StatusResponseStatus.Ready,
        api_name=API_NAME,
        api_version=f"v{API_VERSION}",
    )


@geospatial_map_route(OperationID.ListGeospatialDataSources)
@requires_scope(Scope.DirectAutomatedTest)
def geospatial_map_list_data_sources():
    sources = geospatial_map_db.value.sources
    return ListGeospatialDataSourcesResponse(
        data_sources=[record.to_status() for record in sources.values()]
    )


@geospatial_map_route(OperationID.PutGeospatialDataSource)
@requires_scope(Scope.DirectAutomatedTest)
def geospatial_map_put_data_source(geospatial_data_source_id: str):
    raw_json = flask.request.json
    if raw_json is None:
        return flask.jsonify({"error": "Request did not contain a JSON payload"}), 400
    try:
        req: CreateGeospatialDataSourceRequest = ImplicitDict.parse(
            raw_json, CreateGeospatialDataSourceRequest
        )
    except ValueError as e:
        return (
            flask.jsonify(
                {"error": f"Could not parse CreateGeospatialDataSourceRequest: {e}"}
            ),
            400,
        )

    has_https = req.https_source is not None
    has_inline = req.inline_source is not None
    if has_https == has_inline:
        return (
            flask.jsonify(
                {
                    "error": "Exactly one of `https_source` or `inline_source` must be specified"
                }
            ),
            400,
        )

    if req.inline_source is not None:
        for i, snapshot in enumerate(req.inline_source.snapshots):
            has_ed269 = snapshot.ed269_geozones is not None
            has_ed318 = snapshot.ed318_featurecollection is not None
            if has_ed269 == has_ed318:
                return (
                    flask.jsonify(
                        {
                            "error": f"Snapshot {i} must specify exactly one of `ed269_geozones` or `ed318_featurecollection`"
                        }
                    ),
                    400,
                )

    with geospatial_map_db.transact() as tx:
        if geospatial_data_source_id in tx.value.sources:
            return (
                flask.jsonify(
                    {
                        "error": f"Geospatial data source {geospatial_data_source_id} already exists"
                    }
                ),
                409,
            )
        tx.value.sources[geospatial_data_source_id] = GeospatialMapDataSourceRecord(
            id=geospatial_data_source_id,
            definition=req,
            status=GeospatialDataSourceStatusStatus.Activating,
        )

    status = GeospatialDataSourceStatusStatus.Ready
    message: str | None = None

    if req.https_source is not None:
        fmt = req.https_source.format or GeospatialFormat.ED_269
        try:
            resp = requests.get(req.https_source.url)
            resp.raise_for_status()
            raw_data = resp.json()
        except (requests.RequestException, ValueError) as e:
            status = GeospatialDataSourceStatusStatus.Error
            message = f"Unable to download and parse {req.https_source.url}: {e}"
        else:
            try:
                if fmt == GeospatialFormat.ED_269:
                    ED269Schema.from_dict(raw_data)
                elif fmt == GeospatialFormat.ED_318:
                    ED318Schema.from_dict(raw_data)
                else:
                    status = GeospatialDataSourceStatusStatus.Unsupported
                    message = f"Unsupported geospatial format: {fmt}"
            except ValueError as e:
                status = GeospatialDataSourceStatusStatus.Rejected
                message = (
                    f"Invalid {fmt.value} dataset from {req.https_source.url}: {e}"
                )
    elif req.inline_source is not None:
        for i, snapshot in enumerate(req.inline_source.snapshots):
            try:
                if snapshot.ed269_geozones is not None:
                    ED269Schema.from_dict(snapshot.ed269_geozones)
                elif snapshot.ed318_featurecollection is not None:
                    ED318Schema.from_dict(snapshot.ed318_featurecollection)
            except ValueError as e:
                status = GeospatialDataSourceStatusStatus.Rejected
                message = f"Invalid inline dataset in snapshot {i}: {e}"
                break

    with geospatial_map_db.transact() as tx:
        record = tx.value.sources[geospatial_data_source_id]
        record.status = status
        if message is not None:
            record.message = message
        status_obj = record.to_status()

    return GeospatialDataSourceResponse(data_source=status_obj)


@geospatial_map_route(OperationID.GetGeospatialDataSourceStatus)
@requires_scope(Scope.DirectAutomatedTest)
def geospatial_map_get_data_source_status(geospatial_data_source_id: str):
    record = geospatial_map_db.value.sources.get(geospatial_data_source_id)
    if record is None:
        return (
            flask.jsonify(
                {
                    "error": f"Geospatial data source {geospatial_data_source_id} not found"
                }
            ),
            404,
        )
    return GeospatialDataSourceResponse(data_source=record.to_status())


@geospatial_map_route(OperationID.DeleteGeospatialDataSource)
@requires_scope(Scope.DirectAutomatedTest)
def geospatial_map_delete_data_source(geospatial_data_source_id: str):
    with geospatial_map_db.transact() as tx:
        tx.value.sources.pop(geospatial_data_source_id, None)
    return GeospatialDataSourceResponse(
        data_source=GeospatialDataSourceStatus(
            id=geospatial_data_source_id,
            status=GeospatialDataSourceStatusStatus.Deactivated,
        )
    )


@geospatial_map_route(OperationID.QueryGeospatialMap)
@requires_scope(Scope.Query)
def geospatial_map_query():
    raw_json = flask.request.json
    if raw_json is None:
        return flask.jsonify({"error": "Request did not contain a JSON payload"}), 400
    try:
        req: GeospatialMapQueryRequest = ImplicitDict.parse(
            raw_json, GeospatialMapQueryRequest
        )
    except ValueError as e:
        return (
            flask.jsonify(
                {"error": f"Could not parse GeospatialMapQueryRequest: {str(e)}"}
            ),
            400,
        )

    results = []
    for _ in req.checks:
        # TODO: Actually evaluate check (always returns Present currently)
        results.append(
            GeospatialMapCheckResult(
                features_selection_outcome=GeospatialMapCheckResultFeaturesSelectionOutcome.Present
            )
        )

    return GeospatialMapQueryReply(results=results)
