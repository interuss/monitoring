from abc import ABC, abstractmethod

from monitoring.monitorlib.clients.geospatial_info.data_sources import (
    GeospatialDataSourceDefinition,
    GeospatialDataSourceResponse,
    GeospatialStatusResponse,
    ListGeospatialDataSourcesResponse,
)
from monitoring.monitorlib.clients.geospatial_info.querying import (
    GeospatialFeatureCheck,
    GeospatialFeatureQueryResponse,
)
from monitoring.monitorlib.fetch import QueryError
from monitoring.uss_qualifier.configurations.configuration import ParticipantID


class GeospatialInfoError(QueryError):
    pass


class GeospatialInfoClient(ABC):
    """Client to interact with a USS as a user/app asking for geospatial information and as the test director preparing for tests involving geospatial information."""

    participant_id: ParticipantID

    def __init__(self, participant_id: ParticipantID):
        self.participant_id = participant_id

    # ===== Emulation of user/app actions =====

    @abstractmethod
    def query_geospatial_features(
        self, checks: list[GeospatialFeatureCheck]
    ) -> GeospatialFeatureQueryResponse:
        """Instruct the USS to emulate a normal user/app trying to check for the specified geospatial information.

        Raises:
            * GeospatialInfoError
        """
        raise NotImplementedError()

    # ===== Test preparation activities =====

    @abstractmethod
    def get_status(self) -> GeospatialStatusResponse:
        """Acting as test director, get the readiness status of the geospatial map automated testing interface.

        Raises:
            * GeospatialInfoError
        """
        raise NotImplementedError()

    @abstractmethod
    def list_geospatial_data_sources(self) -> ListGeospatialDataSourcesResponse:
        """Acting as test director, list the geospatial data sources loaded through this interface.

        Raises:
            * GeospatialInfoError
        """
        raise NotImplementedError()

    @abstractmethod
    def put_geospatial_data_source(
        self,
        data_source_id: str,
        definition: GeospatialDataSourceDefinition,
    ) -> GeospatialDataSourceResponse:
        """Acting as test director, instruct the USS to import and activate a geospatial data source.

        Raises:
            * GeospatialInfoError
        """
        raise NotImplementedError()

    @abstractmethod
    def get_geospatial_data_source_status(
        self, data_source_id: str
    ) -> GeospatialDataSourceResponse:
        """Acting as test director, get the status of a geospatial data source.

        Returns a response with `data_source=None` if the USS responds with 404
        (indicating the data source was deactivated or did not exist).

        Raises:
            * GeospatialInfoError
        """
        raise NotImplementedError()

    @abstractmethod
    def delete_geospatial_data_source(
        self, data_source_id: str
    ) -> GeospatialDataSourceResponse:
        """Acting as test director, instruct the USS to deactivate a geospatial data source and its data.

        Raises:
            * GeospatialInfoError
        """
        raise NotImplementedError()
