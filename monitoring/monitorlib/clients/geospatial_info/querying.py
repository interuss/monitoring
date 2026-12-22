from enum import StrEnum

from implicitdict import ImplicitDict, Optional, StringBasedDateTime
from uas_standards.interuss.automated_testing.geospatial_map.v1 import (
    api as geospatial_map_api,
)

from monitoring.monitorlib.fetch import Query
from monitoring.monitorlib.geo import Altitude, LatLngPoint
from monitoring.monitorlib.geotemporal import Volume4D


class OperationalImpact(StrEnum):
    """The specified outcome if a user attempted to plan a flight."""

    Block = "Block"
    """The geospatial feature would cause rejection of that flight (the USS would decline to plan the flight)."""

    Advise = "Advise"
    """The geospatial feature would cause the USS to accompany a successful flight plan (if the flight was successfully planned) with an advisory or condition provided to the operator."""

    BlockOrAdvise = "BlockOrAdvise"
    """The geospatial feature would cause one of 'Block' or 'Advise' to be be true."""


class GeospatialPosition(ImplicitDict):
    """A 2D or 3D geographic position."""

    location: LatLngPoint
    """Position's horizontal (along Earth's surface) location."""

    altitude: Optional[Altitude]
    """Position's height above a vertical reference datum."""

    def to_geospatial_map(self) -> geospatial_map_api.Position:
        if self.altitude is not None:
            return geospatial_map_api.Position(
                location=self.location.to_geospatial_map_api(),
                altitude=self.altitude.to_geospatial_map_api(),
            )
        return geospatial_map_api.Position(
            location=self.location.to_geospatial_map_api()
        )


class ED269Restriction(StrEnum):
    """ED-269 restriction type."""

    PROHIBITED = "PROHIBITED"
    REQ_AUTHORISATION = "REQ_AUTHORISATION"
    CONDITIONAL = "CONDITIONAL"
    NO_RESTRICTION = "NO_RESTRICTION"


class ED269Filter(ImplicitDict):
    """Filter criteria for the selection of Geozones according to ED-269 characteristics."""

    u_space_class: Optional[str]
    """If specified, only select Geozones which are of the specified `u_space_class`."""

    acceptable_restrictions: Optional[list[ED269Restriction]]
    """If specified and non-empty, only select Geozones which are one of the specified restriction types."""

    def to_geospatial_map(self) -> geospatial_map_api.ED269Filters:
        result = geospatial_map_api.ED269Filters()
        if self.u_space_class is not None:
            result.u_space_class = self.u_space_class
        if self.acceptable_restrictions is not None:
            result.acceptable_restrictions = [
                geospatial_map_api.Restriction(r) for r in self.acceptable_restrictions
            ]
        return result


class ED318ZoneType(StrEnum):
    """Operational classification of a UAS geographical zone as defined by EUROCAE ED-318 (`type` property)."""

    PROHIBITED = "PROHIBITED"
    REQ_AUTHORIZATION = "REQ_AUTHORIZATION"
    CONDITIONAL = "CONDITIONAL"
    NO_RESTRICTION = "NO_RESTRICTION"
    USPACE = "USPACE"


class ED318ZoneVariant(StrEnum):
    """Scope variant of a UAS geographical zone as defined by EUROCAE ED-318 (`variant` property)."""

    COMMON = "COMMON"
    CUSTOMIZED = "CUSTOMIZED"


class ED318ZoneReason(StrEnum):
    """Reason for establishing a UAS geographical zone as defined by EUROCAE ED-318 (`reason` property)."""

    AIR_TRAFFIC = "AIR_TRAFFIC"
    SENSITIVE = "SENSITIVE"
    PRIVACY = "PRIVACY"
    POPULATION = "POPULATION"
    NATURE = "NATURE"
    NOISE = "NOISE"
    FOREIGN_TERRITORY = "FOREIGN_TERRITORY"
    EMERGENCY = "EMERGENCY"
    OTHER = "OTHER"


class ED318AuthorityPurpose(StrEnum):
    """Purpose of a zone authority entry as defined by EUROCAE ED-318 (`zoneAuthority[].purpose` property)."""

    AUTHORIZATION = "AUTHORIZATION"
    NOTIFICATION = "NOTIFICATION"
    INFORMATION = "INFORMATION"


class ED318Filter(ImplicitDict):
    """Filter criteria for the selection of Geozones according to ED-318 characteristics."""

    acceptable_types: Optional[list[ED318ZoneType]]
    """If specified and non-empty, only select Geozones which are one of the specified ED-318 zone types."""

    acceptable_variants: Optional[list[ED318ZoneVariant]]
    """If specified and non-empty, only select Geozones whose ED-318 `variant` is one of the specified variants."""

    acceptable_reasons: Optional[list[ED318ZoneReason]]
    """If specified and non-empty, only select Geozones whose ED-318 `reason` list includes at least one of the specified reasons."""

    acceptable_authority_purposes: Optional[list[ED318AuthorityPurpose]]
    """If specified and non-empty, only select Geozones having at least one ED-318 `zoneAuthority` entry whose `purpose` is one of the specified purposes."""

    def to_geospatial_map(self) -> geospatial_map_api.ED318Filters:
        result = geospatial_map_api.ED318Filters()
        if self.acceptable_types is not None:
            result.acceptable_types = [
                geospatial_map_api.ZoneType(t) for t in self.acceptable_types
            ]
        if self.acceptable_variants is not None:
            result.acceptable_variants = [
                geospatial_map_api.ZoneVariant(v) for v in self.acceptable_variants
            ]
        if self.acceptable_reasons is not None:
            result.acceptable_reasons = [
                geospatial_map_api.ZoneReason(r) for r in self.acceptable_reasons
            ]
        if self.acceptable_authority_purposes is not None:
            result.acceptable_authority_purposes = [
                geospatial_map_api.AuthorityPurpose(p)
                for p in self.acceptable_authority_purposes
            ]
        return result


class GeospatialFeatureFilter(ImplicitDict):
    """Filters to select only a subset of geospatial features.  Only geospatial features which are applicable to all specified criteria within this filter set should be selected."""

    position: Optional[GeospatialPosition]
    """If specified, only select geospatial features encompassing this position."""

    volumes4d: Optional[list[Volume4D]]
    """If specified, only select geospatial features at least partially intersecting one or more of these volumes."""

    after: Optional[StringBasedDateTime]
    """If specified, only select geospatial features which encompass at least some times at or after this time."""

    before: Optional[StringBasedDateTime]
    """If specified, only select geospatial features which encompass at least some times at or before this time."""

    restriction_source: Optional[str]
    """If specified, only select geospatial features originating from the named source.  The acceptable values for this field will be established by the test designers and will generally be used to limit responses to only the intended datasets under test even when the USS may have more additional geospatial features from other sources that may otherwise be relevant."""

    operation_rule_set: Optional[str]
    """If specified, only select geospatial features that would be relevant when planning an operation under the specified rule set.  The acceptable values for this field will be established by the test designers and will generally correspond to sets of rules under which the system under test plans operations."""

    resulting_operational_impact: Optional[OperationalImpact]
    """If specified, only select geospatial features that would cause the specified outcome if a user attempted to plan a flight applicable to all the other criteria in this filter set."""

    ed269: Optional[ED269Filter]
    """Filter criteria for the selection of Geozones according to ED-269 characteristics."""

    ed318: Optional[ED318Filter]
    """Filter criteria for the selection of Geozones according to ED-318 characteristics."""

    def to_geospatial_map(self) -> geospatial_map_api.GeospatialFeatureFilterSet:
        result = geospatial_map_api.GeospatialFeatureFilterSet()
        if self.position is not None:
            result.position = self.position.to_geospatial_map()
        if self.volumes4d:
            result.volumes4d = [v.to_geospatial_map_api() for v in self.volumes4d]
        if self.after is not None:
            result.after = self.after
        if self.before is not None:
            result.before = self.before
        if self.restriction_source:
            result.restriction_source = self.restriction_source
        if self.operation_rule_set:
            result.operation_rule_set = self.operation_rule_set
        if self.resulting_operational_impact:
            result.resulting_operational_impact = (
                geospatial_map_api.GeospatialFeatureFilterSetResultingOperationalImpact(
                    self.resulting_operational_impact
                )
            )
        if self.ed269 is not None:
            result.ed269 = self.ed269.to_geospatial_map()
        if self.ed318 is not None:
            result.ed318 = self.ed318.to_geospatial_map()
        return result


class GeospatialFeatureCheck(ImplicitDict):
    filter_sets: list[GeospatialFeatureFilter]
    """Select geospatial features which match any of the specified filter sets."""

    def to_geospatial_map(self) -> geospatial_map_api.GeospatialMapCheck:
        return geospatial_map_api.GeospatialMapCheck(
            filter_sets=[fs.to_geospatial_map() for fs in self.filter_sets]
        )


class SelectionOutcome(StrEnum):
    """Indication of whether one or more applicable geospatial features were selected."""

    Present = "Present"
    """One or more applicable geospatial features were selected."""

    Absent = "Absent"
    """No applicable geospatial features were selected."""

    UnsupportedFilter = "UnsupportedFilter"
    """Applicable geospatial features could not be selected because one or more filter criteria are not supported by the USS."""

    Error = "Error"
    """An error or condition not enumerated above occurred."""


class GeospatialFeatureCheckResult(ImplicitDict):
    features_selection_outcome: SelectionOutcome
    """Indication of whether one or more applicable geospatial features were selected according to the selection criteria of the corresponding check."""

    message: Optional[str]
    """A human-readable description of why the unsuccessful `features_selection_outcome` was reported.  Should only be populated when appropriate according to the value of the `features_selection_outcome` field."""


class GeospatialFeatureQueryResponse(ImplicitDict):
    queries: list[Query]
    """Queries used to accomplish this activity."""

    results: list[GeospatialFeatureCheckResult]
    """Responses to each of the `checks` in the request.  The number of entries in this array should match the number of entries in the `checks` field of the request."""
