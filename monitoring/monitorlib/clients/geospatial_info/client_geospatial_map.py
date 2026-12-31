from implicitdict import ImplicitDict
from uas_standards.interuss.automated_testing.geospatial_map.v1.api import (
    OPERATIONS,
    GeospatialMapQueryReply,
    GeospatialMapQueryRequest,
    OperationID,
    StatusResponse,
)
from uas_standards.interuss.automated_testing.geospatial_map.v1.api import (
    GeospatialDataSourceResponse as APIGeospatialDataSourceResponse,
)
from uas_standards.interuss.automated_testing.geospatial_map.v1.api import (
    GeospatialDataSourceStatus as APIGeospatialDataSourceStatus,
)
from uas_standards.interuss.automated_testing.geospatial_map.v1.api import (
    ListGeospatialDataSourcesResponse as APIListGeospatialDataSourcesResponse,
)
from uas_standards.interuss.automated_testing.geospatial_map.v1.constants import Scope

from monitoring.monitorlib.clients.geospatial_info.client import (
    GeospatialInfoClient,
    GeospatialInfoError,
)
from monitoring.monitorlib.clients.geospatial_info.data_sources import (
    GeospatialDataSourceDefinition,
    GeospatialDataSourceResponse,
    GeospatialDataSourceState,
    GeospatialDataSourceStatus,
    GeospatialInterfaceStatus,
    GeospatialStatusResponse,
    ListGeospatialDataSourcesResponse,
)
from monitoring.monitorlib.clients.geospatial_info.querying import (
    GeospatialFeatureCheck,
    GeospatialFeatureCheckResult,
    GeospatialFeatureQueryResponse,
)
from monitoring.monitorlib.fetch import QueryType, query_and_describe
from monitoring.monitorlib.infrastructure import UTMClientSession
from monitoring.uss_qualifier.configurations.configuration import ParticipantID


def _parse_data_source_status(
    status: APIGeospatialDataSourceStatus,
) -> GeospatialDataSourceStatus:
    if status.message is not None:
        return GeospatialDataSourceStatus(
            id=status.id,
            status=GeospatialDataSourceState(status.status),
            message=status.message,
        )
    return GeospatialDataSourceStatus(
        id=status.id,
        status=GeospatialDataSourceState(status.status),
    )


class GeospatialMapClient(GeospatialInfoClient):
    _session: UTMClientSession

    def __init__(self, session: UTMClientSession, participant_id: ParticipantID):
        super().__init__(participant_id)
        self._session = session

    def query_geospatial_features(
        self, checks: list[GeospatialFeatureCheck]
    ) -> GeospatialFeatureQueryResponse:
        req_checks = [c.to_geospatial_map() for c in checks]

        op = OPERATIONS[OperationID.QueryGeospatialMap]
        req = GeospatialMapQueryRequest(checks=req_checks)
        query = query_and_describe(
            client=self._session,
            verb=op.verb,
            url=op.path,
            query_type=QueryType.InterUSSGeospatialMapV1QueryGeospatialMap,
            participant_id=self.participant_id,
            json=req,
            scope=Scope.Query,
        )
        if query.status_code != 200:
            raise GeospatialInfoError(
                f"Attempt to query geospatial map features returned status {query.status_code} rather than 200 as expected",
                query,
            )
        if query.response.json is None:
            raise GeospatialInfoError(
                "Response to geospatial map query did not contain a JSON body", query
            )
        try:
            api_result = ImplicitDict.parse(
                query.response.json, GeospatialMapQueryReply
            )
        except ValueError as e:
            raise GeospatialInfoError(
                f"Response to geospatial map query could not be parsed: {str(e)}", query
            )

        # API-agnostic and API-specific response formats are currently wire-compatible
        results = [
            ImplicitDict.parse(r, GeospatialFeatureCheckResult)
            for r in (api_result.results or [])
        ]

        return GeospatialFeatureQueryResponse(
            queries=[query],
            results=results,
        )

    def get_status(self) -> GeospatialStatusResponse:
        op = OPERATIONS[OperationID.GetStatus]
        query = query_and_describe(
            client=self._session,
            verb=op.verb,
            url=op.path,
            query_type=QueryType.InterUSSGeospatialMapV1GetStatus,
            participant_id=self.participant_id,
            scope=Scope.DirectAutomatedTest,
        )
        if query.status_code != 200:
            raise GeospatialInfoError(
                f"Attempt to get geospatial map status returned status {query.status_code} rather than 200 as expected",
                query,
            )
        if query.response.json is None:
            raise GeospatialInfoError(
                "Response to geospatial map status did not contain a JSON body", query
            )
        try:
            api_result = ImplicitDict.parse(query.response.json, StatusResponse)
        except ValueError as e:
            raise GeospatialInfoError(
                f"Response to geospatial map status could not be parsed: {str(e)}",
                query,
            )

        resp = GeospatialStatusResponse(
            queries=[query],
            status=GeospatialInterfaceStatus(api_result.status),
        )
        if api_result.api_name is not None:
            resp.api_name = api_result.api_name
        if api_result.api_version is not None:
            resp.api_version = api_result.api_version
        return resp

    def list_geospatial_data_sources(self) -> ListGeospatialDataSourcesResponse:
        op = OPERATIONS[OperationID.ListGeospatialDataSources]
        query = query_and_describe(
            client=self._session,
            verb=op.verb,
            url=op.path,
            query_type=QueryType.InterUSSGeospatialMapV1ListGeospatialDataSources,
            participant_id=self.participant_id,
            scope=Scope.DirectAutomatedTest,
        )
        if query.status_code != 200:
            raise GeospatialInfoError(
                f"Attempt to list geospatial data sources returned status {query.status_code} rather than 200 as expected",
                query,
            )
        if query.response.json is None:
            raise GeospatialInfoError(
                "Response to list geospatial data sources did not contain a JSON body",
                query,
            )
        try:
            api_result = ImplicitDict.parse(
                query.response.json, APIListGeospatialDataSourcesResponse
            )
        except ValueError as e:
            raise GeospatialInfoError(
                f"Response to list geospatial data sources could not be parsed: {str(e)}",
                query,
            )

        return ListGeospatialDataSourcesResponse(
            queries=[query],
            data_sources=[
                _parse_data_source_status(ds) for ds in (api_result.data_sources or [])
            ],
        )

    def put_geospatial_data_source(
        self,
        data_source_id: str,
        definition: GeospatialDataSourceDefinition,
    ) -> GeospatialDataSourceResponse:
        op = OPERATIONS[OperationID.PutGeospatialDataSource]
        url = op.path.format(geospatial_data_source_id=data_source_id)
        req = definition.to_geospatial_map()
        query = query_and_describe(
            client=self._session,
            verb=op.verb,
            url=url,
            query_type=QueryType.InterUSSGeospatialMapV1PutGeospatialDataSource,
            participant_id=self.participant_id,
            json=req,
            scope=Scope.DirectAutomatedTest,
        )
        if query.status_code != 200:
            raise GeospatialInfoError(
                f"Attempt to put geospatial data source returned status {query.status_code} rather than 200 as expected",
                query,
            )
        if query.response.json is None:
            raise GeospatialInfoError(
                "Response to put geospatial data source did not contain a JSON body",
                query,
            )
        try:
            api_result = ImplicitDict.parse(
                query.response.json, APIGeospatialDataSourceResponse
            )
        except ValueError as e:
            raise GeospatialInfoError(
                f"Response to put geospatial data source could not be parsed: {str(e)}",
                query,
            )

        return GeospatialDataSourceResponse(
            queries=[query],
            data_source=_parse_data_source_status(api_result.data_source),
        )

    def get_geospatial_data_source_status(
        self, data_source_id: str
    ) -> GeospatialDataSourceResponse:
        op = OPERATIONS[OperationID.GetGeospatialDataSourceStatus]
        url = op.path.format(geospatial_data_source_id=data_source_id)
        query = query_and_describe(
            client=self._session,
            verb=op.verb,
            url=url,
            query_type=QueryType.InterUSSGeospatialMapV1GetGeospatialDataSourceStatus,
            participant_id=self.participant_id,
            scope=Scope.DirectAutomatedTest,
        )
        if query.status_code == 404:
            return GeospatialDataSourceResponse(queries=[query], data_source=None)
        if query.status_code != 200:
            raise GeospatialInfoError(
                f"Attempt to get geospatial data source status returned status {query.status_code} rather than 200 or 404 as expected",
                query,
            )
        if query.response.json is None:
            raise GeospatialInfoError(
                "Response to get geospatial data source status did not contain a JSON body",
                query,
            )
        try:
            api_result = ImplicitDict.parse(
                query.response.json, APIGeospatialDataSourceResponse
            )
        except ValueError as e:
            raise GeospatialInfoError(
                f"Response to get geospatial data source status could not be parsed: {str(e)}",
                query,
            )

        return GeospatialDataSourceResponse(
            queries=[query],
            data_source=_parse_data_source_status(api_result.data_source),
        )

    def delete_geospatial_data_source(
        self, data_source_id: str
    ) -> GeospatialDataSourceResponse:
        op = OPERATIONS[OperationID.DeleteGeospatialDataSource]
        url = op.path.format(geospatial_data_source_id=data_source_id)
        query = query_and_describe(
            client=self._session,
            verb=op.verb,
            url=url,
            query_type=QueryType.InterUSSGeospatialMapV1DeleteGeospatialDataSource,
            participant_id=self.participant_id,
            scope=Scope.DirectAutomatedTest,
        )
        if query.status_code != 200:
            raise GeospatialInfoError(
                f"Attempt to delete geospatial data source returned status {query.status_code} rather than 200 as expected",
                query,
            )
        if query.response.json is None:
            raise GeospatialInfoError(
                "Response to delete geospatial data source did not contain a JSON body",
                query,
            )
        try:
            api_result = ImplicitDict.parse(
                query.response.json, APIGeospatialDataSourceResponse
            )
        except ValueError as e:
            raise GeospatialInfoError(
                f"Response to delete geospatial data source could not be parsed: {str(e)}",
                query,
            )

        return GeospatialDataSourceResponse(
            queries=[query],
            data_source=_parse_data_source_status(api_result.data_source),
        )
