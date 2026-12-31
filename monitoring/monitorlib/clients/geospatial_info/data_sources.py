from enum import StrEnum

from implicitdict import ImplicitDict, Optional, StringBasedDateTime
from uas_standards.interuss.automated_testing.geospatial_map.v1 import (
    api as geospatial_map_api,
)

from monitoring.monitorlib.fetch import Query


class GeospatialInterfaceStatus(StrEnum):
    """The status of the geospatial map automated testing interface."""

    Starting = "Starting"
    """The interface is starting and the automated test driver should wait before sending requests."""

    Ready = "Ready"
    """The interface is ready to receive test requests."""


class GeospatialStatusResponse(ImplicitDict):
    queries: list[Query]
    """Queries used to accomplish this activity."""

    status: GeospatialInterfaceStatus
    """The status of this automated testing interface."""

    api_name: Optional[str]
    """Indication of the API implemented at this URL."""

    api_version: Optional[str]
    """Indication of the API version implemented at this URL."""


class GeospatialDataFormat(StrEnum):
    """The format of the geospatial data provided by a data source."""

    ED_269 = "ED-269"
    ED_318 = "ED-318"


class GeospatialHttpsSource(ImplicitDict):
    """Geospatial data fetched from an HTTPS URL."""

    url: str
    """The URL at which the Geospatial data shall be downloaded from."""

    format: Optional[GeospatialDataFormat]
    """The format of the geospatial data provided by the source."""

    def to_geospatial_map(self) -> geospatial_map_api.GeospatialHttpsSource:
        if self.format is not None:
            return geospatial_map_api.GeospatialHttpsSource(
                url=self.url,
                format=geospatial_map_api.GeospatialFormat(self.format),
            )
        return geospatial_map_api.GeospatialHttpsSource(url=self.url)


class GeospatialDataSnapshot(ImplicitDict):
    """A complete geospatial dataset snapshot that becomes active at a specified time.

    Exactly one dataset payload field (`ed269_geozones` or `ed318_featurecollection`) must be specified.
    """

    valid_after: Optional[StringBasedDateTime]
    """Time at which this snapshot becomes valid. If omitted, valid immediately upon activation."""

    ed269_geozones: Optional[dict]
    """The ED-269 geospatial dataset payload for this snapshot."""

    ed318_featurecollection: Optional[dict]
    """The ED-318 geospatial dataset payload for this snapshot."""

    def to_geospatial_map(self) -> geospatial_map_api.GeospatialDataSnapshot:
        result = geospatial_map_api.GeospatialDataSnapshot()
        if self.valid_after is not None:
            result.valid_after = geospatial_map_api.Time(value=self.valid_after)
        if self.ed269_geozones is not None:
            result.ed269_geozones = self.ed269_geozones
        if self.ed318_featurecollection is not None:
            result.ed318_featurecollection = self.ed318_featurecollection
        return result


class GeospatialInlineSource(ImplicitDict):
    """Geospatial data provided directly inline as one or more dataset snapshots."""

    snapshots: list[GeospatialDataSnapshot]
    """The set of geospatial dataset snapshots representing the dataset provided by this data source over time."""

    def to_geospatial_map(self) -> geospatial_map_api.GeospatialInlineSource:
        return geospatial_map_api.GeospatialInlineSource(
            snapshots=[s.to_geospatial_map() for s in self.snapshots]
        )


class GeospatialDataSourceDefinition(ImplicitDict):
    """Specification of a geospatial data source to import and activate.

    Exactly one of `https_source` or `inline_source` must be specified.
    """

    https_source: Optional[GeospatialHttpsSource]
    inline_source: Optional[GeospatialInlineSource]

    def to_geospatial_map(
        self,
    ) -> geospatial_map_api.CreateGeospatialDataSourceRequest:
        result = geospatial_map_api.CreateGeospatialDataSourceRequest()
        if self.https_source is not None:
            result.https_source = self.https_source.to_geospatial_map()
        if self.inline_source is not None:
            result.inline_source = self.inline_source.to_geospatial_map()
        return result


class GeospatialDataSourceState(StrEnum):
    """The status of a geospatial data source and the handling of its data by the USS."""

    Activating = "Activating"
    Ready = "Ready"
    Deactivating = "Deactivating"
    Deactivated = "Deactivated"
    Unsupported = "Unsupported"
    Rejected = "Rejected"
    Error = "Error"


class GeospatialDataSourceStatus(ImplicitDict):
    """Status of a geospatial data source in the USS."""

    id: str
    """ID of this geospatial data source."""

    status: GeospatialDataSourceState
    """The status of the geospatial data source."""

    message: Optional[str]
    """Human-readable explanation of the status, required when status is `Unsupported`, `Rejected`, or `Error`."""


class GeospatialDataSourceResponse(ImplicitDict):
    queries: list[Query]
    """Queries used to accomplish this activity."""

    data_source: Optional[GeospatialDataSourceStatus]
    """Status of the geospatial data source, or None when a status lookup returned 404 (not found / deactivated)."""


class ListGeospatialDataSourcesResponse(ImplicitDict):
    queries: list[Query]
    """Queries used to accomplish this activity."""

    data_sources: list[GeospatialDataSourceStatus]
    """Geospatial data sources loaded by the USS admin at the request of the test director."""
