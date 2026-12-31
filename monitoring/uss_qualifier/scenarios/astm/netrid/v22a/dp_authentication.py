from datetime import UTC, datetime

from implicitdict import StringBasedDateTime
from s2sphere import Angle, LatLng, LatLngRect

from monitoring.monitorlib.clients.mock_uss.interactions import (
    AuthenticatedRIDClient,
    Interaction,
    QueryDirection,
)
from monitoring.monitorlib.fetch import QueryType
from monitoring.uss_qualifier.resources.interuss.mock_uss.client import MockUSSResource
from monitoring.uss_qualifier.resources.interuss.uss_identification import (
    USSIdentificationResource,
)
from monitoring.uss_qualifier.resources.netrid import (
    FlightDataResource,
    NetRIDObserversResource,
    NetRIDServiceProviders,
)
from monitoring.uss_qualifier.scenarios.astm.netrid.injection import (
    InjectedTest,
    inject_flights,
)
from monitoring.uss_qualifier.scenarios.interuss.mock_uss.test_steps import (
    get_clock,
    get_mock_uss_interactions,
)
from monitoring.uss_qualifier.scenarios.scenario import (
    ScenarioDidNotStopError,
    TestScenario,
)
from monitoring.uss_qualifier.suites.suite import ExecutionContext


def _authenticated_reads(
    interactions: list[Interaction],
    operation: QueryType,
    expected: AuthenticatedRIDClient,
    flight_id: str,
) -> bool:
    found = False
    for item in interactions:
        q = item.query
        if (
            item.direction != QueryDirection.Incoming
            or q.get("query_type") != operation
        ):
            continue
        if (
            q.request.method != "GET"
            or q.status_code in (401, 403)
            or item.get("authenticated_rid_client") != expected
        ):
            return False
        # A service error can follow successful authentication. It cannot
        # supply positive evidence, but the DP may legitimately retry.
        if q.status_code != 200:
            continue
        body = q.response.get("json") or {}
        if operation == QueryType.F3411v22aUSSSearchFlights:
            found |= any(f.get("id") == flight_id for f in body.get("flights", []))
        elif operation == QueryType.F3411v22aUSSGetFlightDetails:
            found |= body.get("details", {}).get("id") == flight_id
    return found


def _identity(
    identification: USSIdentificationResource, participant: str
) -> AuthenticatedRIDClient:
    identities = identification.identifiers
    if participant not in identities:
        raise ValueError("Missing observer identification")
    tokens = identities[participant].get("access_tokens") or []
    if len(tokens) != 1 or not tokens[0].get("issuer") or not tokens[0].get("subject"):
        raise ValueError("Specify one issuer and subject for the observer")
    expected = AuthenticatedRIDClient(
        issuer=tokens[0].issuer, subject=tokens[0].subject
    )
    for other, identifiers in identities.items():
        if other == participant:
            continue
        for token in identifiers.get("access_tokens") or []:
            if (not token.get("issuer") or token.issuer == expected.issuer) and (
                not token.get("subject") or token.subject == expected.subject
            ):
                raise ValueError("Ambiguous observer access token identity")
    return expected


class DisplayProviderAuthentication(TestScenario):
    def __init__(
        self,
        flights_data: FlightDataResource,
        mock_sp: NetRIDServiceProviders,
        mock_uss: MockUSSResource,
        observers: NetRIDObserversResource,
        uss_identification: USSIdentificationResource,
    ):
        super().__init__()
        self._flights = flights_data
        self._providers = mock_sp
        self._mock = mock_uss.mock_uss
        [self._observer] = observers.observers
        [self._sp] = mock_sp.service_providers
        if (
            self._sp.injection_base_url.rstrip("/")
            != self._mock.base_url.rstrip("/") + "/ridsp/injection"
            or self._sp.participant_id != self._mock.participant_id
        ):
            raise ValueError(
                "Injection and interaction logging must use the same mock RID SP"
            )
        self._identity = _identity(uss_identification, self._observer.participant_id)
        self._tests: list[InjectedTest] = []

    def run(self, context: ExecutionContext) -> None:
        self.begin_test_scenario(context)
        self.begin_test_case("Display provider requests")
        self.begin_test_step("Injection")
        flights, self._tests = inject_flights(self, self._flights, self._providers)
        [injected] = flights
        self.end_test_step()

        self.begin_test_step("Observe flight")
        first = injected.flight.telemetry[0]
        if first.timestamp is None or first.position is None:
            raise ValueError("The test flight needs a timestamped first position")
        delay = (first.timestamp.datetime - datetime.now(UTC)).total_seconds() + 1
        if delay > 0:
            self.sleep(delay, "Wait for the first injected aircraft position")
        origin = LatLng.from_degrees(first.position.lat, first.position.lng)
        view = LatLngRect.from_point(origin).convolve_with_cap(
            Angle.from_degrees(0.002)
        )
        start = get_clock(self, self._mock)
        flight_id = injected.flight.get_id(start)
        if not flight_id:
            raise ValueError(
                "The injected flight must have active details at its first position"
            )
        participant = self._observer.participant_id
        with self.check("Observation succeeds", participant) as check:
            display, search = self._observer.observe_system(view)
            self.record_query(search)
            visible = display.flights if display and display.get("flights") else []
            if not visible or len(visible) != 1:
                check.record_failed(
                    "Expected a single displayed flight",
                    query_timestamps=[search.timestamp],
                )
                raise ScenarioDidNotStopError(check)
            details, detail = self._observer.observe_flight_details(visible[0].id)
            self.record_query(detail)
            if details is None:
                check.record_failed(
                    "Could not retrieve flight details",
                    query_timestamps=[detail.timestamp],
                )
                raise ScenarioDidNotStopError(check)
        self.end_test_step()

        self.begin_test_step("Inspect received requests")
        interactions, log = get_mock_uss_interactions(
            self, self._mock, StringBasedDateTime(start)
        )
        for name, operation in (
            ("Authenticated flight search", QueryType.F3411v22aUSSSearchFlights),
            ("Authenticated flight details", QueryType.F3411v22aUSSGetFlightDetails),
        ):
            with self.check(name, participant) as check:
                if not _authenticated_reads(
                    interactions, operation, self._identity, flight_id
                ):
                    check.record_failed(
                        "Expected authenticated requests from the observer for the injected flight",
                        query_timestamps=[
                            search.timestamp,
                            detail.timestamp,
                            log.timestamp,
                        ],
                    )
        self.end_test_step()
        self.end_test_case()
        self.end_test_scenario()

    def cleanup(self) -> None:
        self.begin_cleanup()
        for test in self._tests:
            with self.check(
                "Successful test deletion", self._sp.participant_id
            ) as check:
                q = self._sp.delete_test(test.test_id, test.version)
                self.record_query(q)
                if q.status_code != 200:
                    check.record_failed(
                        "Could not delete injected flight",
                        query_timestamps=[q.timestamp],
                    )
        self.end_cleanup()
