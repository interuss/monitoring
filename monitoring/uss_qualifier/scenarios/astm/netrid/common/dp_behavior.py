import math
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import TypeVar
from urllib.parse import parse_qs, urlparse

import arrow
import s2sphere
from s2sphere import Angle, LatLngRect

from monitoring.monitorlib import geo
from monitoring.monitorlib.clients.mock_uss.interactions import (
    Interaction,
    QueryDirection,
)
from monitoring.monitorlib.fetch import Query
from monitoring.monitorlib.ids import register_resource_type
from monitoring.monitorlib.rid import RIDVersion
from monitoring.monitorlib.temporal import Time
from monitoring.uss_qualifier.resources.astm.f3411.dss import DSSInstancesResource
from monitoring.uss_qualifier.resources.interuss import IDGeneratorResource
from monitoring.uss_qualifier.resources.interuss.mock_uss.client import (
    MockUSSClient,
    MockUSSResource,
)
from monitoring.uss_qualifier.resources.interuss.uss_identification import (
    USSIdentificationResource,
)
from monitoring.uss_qualifier.resources.netrid import (
    NetRIDObserversResource,
    ServiceAreaResource,
)
from monitoring.uss_qualifier.resources.netrid.observers import RIDSystemObserver
from monitoring.uss_qualifier.scenarios.astm.netrid.dss_wrapper import DSSWrapper
from monitoring.uss_qualifier.scenarios.interuss.mock_uss.asset_claims import (
    EXCLUSIVE_MOCK_USS_NOTIFICATIONS,
)
from monitoring.uss_qualifier.scenarios.interuss.mock_uss.test_steps import (
    direction_filter,
    get_mock_uss_interactions,
)
from monitoring.uss_qualifier.scenarios.scenario import (
    DISTANCE_ERROR_TOLERANCE_FRACTION,
    GenericTestScenario,
    requires_asset_claims,
)
from monitoring.uss_qualifier.suites.suite import ExecutionContext

TOperationResult = TypeVar("TOperationResult")

EXPECTED_SP_QUERIES = 2
"""Number of queries to the SP that the two valid display queries of this test case are expected to elicit."""

SP_QUERY_OBSERVATION_RETRIES = 5
SP_QUERY_OBSERVATION_DELAY_S = 1
"""A Display Provider does not necessarily query the Service Provider while it is answering a display request:
F3411-22a 5.5.4.2 describes the Display Provider making periodic requests to the applicable Service Providers, and
NOTE 12(e) under 5.5.4.4 names once per second as the reference cadence for doing so. Its queries to the SP are
therefore spread over time rather than aligned with the display requests that motivated them, so allow several of
those periods to elapse before concluding that it did not query the SP at all."""


@requires_asset_claims(EXCLUSIVE_MOCK_USS_NOTIFICATIONS)
class DisplayProviderBehavior(GenericTestScenario):
    """
    A scenario that attempts to cause a Display Provider to misbehave.
    """

    SUB_TYPE = register_resource_type(400, "ISA")

    _observers: list[RIDSystemObserver]
    _mock_uss: MockUSSClient

    _dss_wrapper: DSSWrapper | None
    _isa_id: str
    _isa_area: list[s2sphere.LatLng]

    _identification: USSIdentificationResource | None

    def __init__(
        self,
        observers: NetRIDObserversResource,  # Display providers being tested
        mock_uss: MockUSSResource,  # Mock USS playing the role of an SP
        id_generator: IDGeneratorResource,  # provides the ISA IS to be used
        dss_pool: DSSInstancesResource,
        isa: ServiceAreaResource,  # area for which the ISA is created
        uss_identification: USSIdentificationResource | None = None,
    ):
        super().__init__()
        self._observers = observers.observers
        self._mock_uss = mock_uss.mock_uss
        self._dss_wrapper = DSSWrapper(self, dss_pool.dss_instances[0])
        self._isa_id = id_generator.id_factory.make_id(self.SUB_TYPE)
        self._isa = isa
        self._isa_area = isa.s2_vertices()
        self._identification = uss_identification

        isa_center = geo.center_of_mass(self._isa_area)
        degree_per_km = 360 / geo.EARTH_CIRCUMFERENCE_KM

        # A 1km by 1km square that has a diagonal below the allowed maximum:
        # Note that convolve_with_cap is used to expand the point to a square
        # (you might be tempted to use expanded() but it's not what we need here)
        self._small_rect = LatLngRect.from_point(isa_center).convolve_with_cap(
            Angle.from_degrees(1 * degree_per_km)
        )

        limit_diagonal_length_ok = self._rid_version.max_diagonal_km * (
            1 - DISTANCE_ERROR_TOLERANCE_FRACTION
        )

        limit_side_km = limit_diagonal_length_ok / math.sqrt(2)
        self._limit_rect = LatLngRect.from_point(isa_center).convolve_with_cap(
            Angle.from_degrees(limit_side_km * degree_per_km / 2)
        )

        limit_diagonal_length_fail = self._rid_version.max_diagonal_km * (
            1 + DISTANCE_ERROR_TOLERANCE_FRACTION
        )

        self._too_big_rect = LatLngRect.from_point(isa_center).convolve_with_cap(
            Angle.from_degrees(limit_diagonal_length_fail * degree_per_km / 2)
        )

    @property
    def _rid_version(self) -> RIDVersion:
        raise NotImplementedError(
            "NominalBehavior test scenario subclass must specify _rid_version"
        )

    def run(self, context: ExecutionContext):
        self.begin_test_scenario(context)

        self.begin_test_case("Setup")
        self.begin_test_step("Clean workspace")
        self._clean_isa()
        self.end_test_step()
        self.end_test_case()

        self.begin_test_case("Subscription priming")
        self.begin_test_step("Query observers")
        for observer in self._observers:
            self._step_query_ok_diagonal(observer)
        self.end_test_step()
        self.end_test_case()

        self.begin_test_case("Create flight")
        self.begin_test_step("Create ISA")
        # Create an ISA that points to the mock_uss playing the role of an SP
        self._step_create_isa()
        self.end_test_step()
        self.end_test_case()

        self.begin_test_case("Display Provider Behavior")

        for obs in self._observers:
            self.begin_test_step("Note remote clock")
            test_case_start_time, query = self._mock_uss.get_clock()
            self.record_query(query)
            with self.check(
                "mock_uss clock time retrievable", self._mock_uss.participant_id
            ) as check:
                if test_case_start_time is None:
                    check.record_failed(
                        "mock_uss clock time was not retrievable",
                        f"mock_uss responded {query.response.status_code} without a valid clock time; is mock_uss running the latest version of `monitoring`?",
                        queries=query,
                    )
            self.end_test_step()

            self.begin_test_step("Query acceptable diagonal area")
            # Query the DP for the exact area of the ISA
            self._step_query_ok_diagonal(obs)
            self.end_test_step()

            self.begin_test_step("Query maximum diagonal area")
            # Query the DP with the maximum diagonal area
            self._step_query_maximum_diagonal(obs)
            self.end_test_step()

            self.begin_test_step("Query too long diagonal")
            self._step_query_too_big_diagonal(obs)
            self.end_test_step()

            if test_case_start_time:
                self.begin_test_step("Verify query to SP")
                self._step_validate_queries_to_sp(obs, test_case_start_time)
                self.end_test_step()

        self.end_test_case()
        self.end_test_scenario()

    def _mock_sp_base_url(self):
        if self._rid_version == RIDVersion.f3411_19:
            return self._mock_uss.base_url + "/mock/ridsp"
        elif self._rid_version == RIDVersion.f3411_22a:
            return self._mock_uss.base_url + "/mock/ridsp/v2"

    def _step_create_isa(self):
        start_time = arrow.utcnow().datetime
        end_time = start_time + timedelta(minutes=5)

        with self.check("Create an ISA", [self._dss_wrapper.participant_id]) as check:
            isa_change = self._dss_wrapper.put_isa(
                main_check=check,
                area_vertices=self._isa_area,
                start_time=start_time,
                end_time=end_time,
                uss_base_url=self._mock_sp_base_url(),
                isa_id=self._isa_id,
                alt_lo=self._isa.altitude_min,
                alt_hi=self._isa.altitude_max,
                isa_version=None,
            )
            self._isa_version = isa_change.dss_query.isa.version

        if self._identification is not None:
            # Attribute notifications to participants when possible
            for base_url, notification in isa_change.notifications.items():
                self._identification.attribute_query_server(notification.query)

            # For any attributed notifications, check that the recipient acknowledged them correctly
            for base_url, notification in isa_change.notifications.items():
                if notification.participant_id is None:
                    continue  # Could not attribute this notification to a participant
                with self.check(
                    "DP accepted ISA notification", notification.participant_id
                ) as check:
                    if notification.status_code not in (204, 200):
                        check.record_failed(
                            summary=f"ISA change notification failed {notification.status_code}",
                            details=f"Expected 204 response from notification that ISA changed, but instead received {notification.status_code}",
                            query_timestamps=[notification.query.timestamp],
                        )

    def _step_query_ok_diagonal(self, observer: RIDSystemObserver):
        with self.check(
            "Observation query succeeds",
            [observer.participant_id],
        ) as check:
            observation, query = observer.observe_system(self._small_rect)
            self.record_query(query)
            if query.status_code != 200:
                check.record_failed(
                    summary="Query to display provider failed",
                    details=f"Valid observation query failed with status code {query.status_code}: {query.error_message}",
                    query_timestamps=[query.timestamp],
                )

    def _step_query_maximum_diagonal(self, observer: RIDSystemObserver):
        with self.check(
            "Maximum diagonal area query succeeds",
            [observer.participant_id],
        ) as check:
            observation, query = observer.observe_system(self._limit_rect)
            self.record_query(query)
            if query.status_code != 200:
                check.record_failed(
                    summary="Query to display provider failed",
                    details=f"Valid observation query failed with status code {query.status_code}: {query.error_message}",
                    query_timestamps=[query.timestamp],
                )

    def _step_query_too_big_diagonal(self, observer: RIDSystemObserver):
        with self.check(
            "Too long diagonal query fails",
            [observer.participant_id],
        ) as check:
            observation, query = observer.observe_system(self._too_big_rect)
            self.record_query(query)
            if not (400 <= query.status_code < 500):
                check.record_failed(
                    summary="Query to display provider succeeded",
                    details=f"Invalid observation query succeeded with status code {query.status_code}: {query.error_message}",
                    query_timestamps=[query.timestamp],
                )

    def _step_validate_queries_to_sp(
        self, observer: RIDSystemObserver, test_step_start_time: datetime
    ):
        def flight_search_filter(interaction: Interaction) -> bool:
            return (
                "/uss/flights?view=" in interaction.query.request.url
                and interaction.query.request.method == "GET"
            )

        def fetch_interactions() -> tuple[list[Interaction], Query]:
            return get_mock_uss_interactions(
                self,
                self._mock_uss,
                Time(test_step_start_time),
                direction_filter(QueryDirection.Incoming),
                flight_search_filter,
            )

        def enough_queries(raw: tuple[list[Interaction], Query]) -> bool:
            return len(raw[0]) >= EXPECTED_SP_QUERIES

        # The queries to the SP are not necessarily made while the display queries above are being answered:
        # we optimistically look early, and retry until the permissible delay has passed or we have seen them.
        interactions, q = self._retry(
            fetch_interactions,
            retries=SP_QUERY_OBSERVATION_RETRIES,
            delay_s=SP_QUERY_OBSERVATION_DELAY_S,
            delay_reason="waiting for the display provider to query the service provider",
            was_successful=enough_queries,
        )

        with self.check("DP queried SP", observer.participant_id) as check:
            if len(interactions) == 0:
                check.record_failed(
                    summary="No queries to SP",
                    details=f"No queries to SP were found from the observer under test for participant {observer.participant_id}",
                    query_timestamps=[q.timestamp],
                )
                return

            if len(interactions) < EXPECTED_SP_QUERIES:
                check.record_failed(
                    summary=f"Expected at least {EXPECTED_SP_QUERIES} queries to SP",
                    details=f"Found only {len(interactions)} query/queries to SP from observer under test for participant {observer.participant_id} over the {SP_QUERY_OBSERVATION_RETRIES * SP_QUERY_OBSERVATION_DELAY_S} seconds following the display queries",
                    query_timestamps=[q.timestamp],
                )

        with self.check(
            "No query to SP exceeded the maximum diagonal", observer.participant_id
        ) as check:
            # The requested are is url-encoded, eg:
            # <base_url>/uss/flights?view=37.17781782172688,-80.60691130981752,37.22228217827311,-80.55108869018248&recent_positions_duration=60"
            for fq in interactions:
                parsed_url = urlparse(fq.query.request.url)
                query_params = parse_qs(parsed_url.query)
                view_rect = geo.make_latlng_rect(query_params["view"][0])
                if (
                    geo.get_latlngrect_diagonal_km(view_rect)
                    > self._rid_version.max_diagonal_km
                ):
                    check.record_failed(
                        summary="Query to SP exceeded the maximum diagonal",
                        details=f"Query to SP from observer under test for participant {observer.participant_id} exceeded the maximum diagonal.",
                        query_timestamps=[q.timestamp],
                    )

    def _retry(
        self,
        operation: Callable[[], TOperationResult],
        retries: int,
        delay_s: float,
        delay_reason: str,
        was_successful: Callable[[TOperationResult], bool],
    ) -> TOperationResult:
        """Retry an operation with a delay, up to a certain number of retries,
        until the condition is met or retries are exhausted.
        """
        result = operation()
        for attempt in range(retries):
            if was_successful(result):
                return result
            self.sleep(timedelta(seconds=delay_s), delay_reason)
            result = operation()
        return result

    def _clean_isa(self):
        with self.check(
            "Removed pre-existing ISA",
            self._dss_wrapper.participant_id,
        ) as check:
            self._dss_wrapper.cleanup_isa(check, self._isa_id)

    def cleanup(self):
        self.begin_cleanup()
        self._clean_isa()
        self.end_cleanup()
