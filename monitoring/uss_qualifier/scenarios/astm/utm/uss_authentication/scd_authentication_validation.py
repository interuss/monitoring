import uuid

import arrow
from implicitdict import StringBasedDateTime
from uas_standards.astm.f3548.v21.api import (
    OPERATIONS,
    ErrorReport,
    ExchangeRecord,
    ExchangeRecordRecorderRole,
    OperationalIntentReference,
    OperationID,
    PutOperationalIntentDetailsParameters,
    SubscriptionState,
    Time,
)
from uas_standards.astm.f3548.v21.constants import Scope

from monitoring.monitorlib.clients.flight_planning.flight_info import (
    AirspaceUsageState,
    UasState,
)
from monitoring.monitorlib.clients.flight_planning.flight_info_template import (
    FlightInfoTemplate,
)
from monitoring.monitorlib.fetch import QueryType
from monitoring.monitorlib.infrastructure import (
    utm_client_session_factory,
)
from monitoring.uss_qualifier.resources.astm.f3548.v21.dss import (
    DSSInstanceResource,
)
from monitoring.uss_qualifier.resources.astm.f3548.v21.uss import (
    USSInstance,
)
from monitoring.uss_qualifier.resources.communications import AuthAdapterResource
from monitoring.uss_qualifier.resources.flight_planning import (
    FlightIntentsResource,
    FlightPlannerResource,
)
from monitoring.uss_qualifier.resources.flight_planning.flight_intent_validation import (
    ExpectedFlightIntent,
    validate_flight_intent_templates,
)
from monitoring.uss_qualifier.scenarios.astm.utm.auth_validator import (
    GenericAuthValidator,
)
from monitoring.uss_qualifier.scenarios.astm.utm.test_steps import (
    OpIntentValidator,
)
from monitoring.uss_qualifier.scenarios.astm.utm.uss_authentication.endpoint_auth_validator import (
    EndpointAuthValidator,
)
from monitoring.uss_qualifier.scenarios.flight_planning.state import FlightPlanningState
from monitoring.uss_qualifier.scenarios.flight_planning.test_steps import (
    cleanup_flights,
    plan_flight,
)
from monitoring.uss_qualifier.scenarios.scenario import (
    ScenarioCannotContinueError,
    TestScenario,
)
from monitoring.uss_qualifier.suites.suite import ExecutionContext


class SCDAuthenticationValidation(TestScenario):
    """
    A scenario that verifies that a USS properly authenticates requests to the
    strategic coordination endpoints required by ASTM F3548-21 USS0105,1, 3,
    and 4 with the appropriate status code and error response body.
    """

    def __init__(
        self,
        tested_uss: FlightPlannerResource,
        utm_auth: AuthAdapterResource,
        dss: DSSInstanceResource,
        flight_intents: FlightIntentsResource,
    ):
        super().__init__()
        self.flight_planning_state = FlightPlanningState()
        self.tested_uss = tested_uss
        self.utm_auth = utm_auth
        self.flight_1 = self._init_flight_template(flight_intents=flight_intents)
        self.dss = dss.get_instance(
            {
                Scope.StrategicCoordination: "search for operational intent references to obtain USS base URL"
            }
        )
        self.utm_auth.assert_scopes_available(
            scopes_required={
                Scope.StrategicCoordination: "act as a peer USS calling the USS under test"
            },
            consumer_name=f"{self.__class__.__name__} test scenario",
        )

    def _init_flight_template(
        self, flight_intents: FlightIntentsResource
    ) -> FlightInfoTemplate:
        templates = flight_intents.get_flight_intents()
        expected_flight_intents = [
            ExpectedFlightIntent(
                "flight_1",
                "Flight 1",
                usage_state=AirspaceUsageState.Planned,
                uas_state=UasState.Nominal,
            ),
        ]
        try:
            validate_flight_intent_templates(templates, expected_flight_intents)
        except ValueError as e:
            raise ValueError(
                f"`{self.me()}` TestScenario requirements for flight_intents not met: {e}"
            )
        return templates["flight_1"]

    def run(self, context: ExecutionContext):
        self.begin_test_scenario(context)
        self.record_note("Tested USS", self.tested_uss.participant_id)

        self.begin_test_case("Setup")
        self.begin_test_step("Successfully plan flight")
        oi_ref = self._resolve_oi_ref()
        uss = self._resolve_uss(oi_ref)
        self.record_note("USS base URL", uss.base_url)
        self.end_test_step()
        self.end_test_case()

        self.begin_test_case("Endpoint authorization")

        self.begin_test_step("Get operational intent details authentication")
        self._verify_get_oi_details(uss)
        self.end_test_step()

        self.begin_test_step("Notify operational intent details changed authentication")
        self._verify_notify_oi_details_changed(uss, oi_ref)
        self.end_test_step()

        self.begin_test_step("Make USS report authentication")
        self._verify_make_uss_report(uss)
        self.end_test_step()

        self.end_test_case()

        self.end_test_scenario()

    def _resolve_oi_ref(self) -> OperationalIntentReference:
        flight = self.flight_1.resolve(self.time_context.evaluate_now())
        with OpIntentValidator(
            self,
            self.tested_uss.client,
            self.dss,
            flight.basic_information.area.bounding_volume.to_f3548v21(),
        ) as validator:
            _, _, as_planned = plan_flight(
                self,
                self.tested_uss.client,
                flight,
                flight_planning_state=self.flight_planning_state,
            )
            oi_ref = validator.expect_shared(as_planned)
        if oi_ref is None:
            raise ScenarioCannotContinueError(
                "Could not find the operational intent reference created by the USS under test"
            )
        return oi_ref

    def _resolve_uss(self, oi_ref: OperationalIntentReference) -> USSInstance:
        base_url = oi_ref.uss_base_url
        return USSInstance(
            participant_id=self.tested_uss.participant_id,
            base_url=base_url,
            client=utm_client_session_factory.get_session(
                base_url, self.utm_auth.adapter
            ),
        )

    def _verify_get_oi_details(self, uss: USSInstance):
        op = OPERATIONS[OperationID.GetOperationalIntentDetails]
        EndpointAuthValidator(
            scenario=self,
            operation_name="Get operational intent details",
            auth_target=uss,
            client_scopes=self.utm_auth.scopes,
            valid_scopes=[Scope.StrategicCoordination],
            query_kwargs=dict(
                verb=op.verb,
                url=op.path.format(entityid=str(uuid.uuid4())),
                query_type=QueryType.F3548v21USSGetOperationalIntentDetails,
                participant_id=uss.participant_id,
            ),
        ).verify_endpoint_authentication()

    def _verify_notify_oi_details_changed(
        self, uss: USSInstance, oi_ref: OperationalIntentReference
    ):
        op = OPERATIONS[OperationID.NotifyOperationalIntentDetailsChanged]
        EndpointAuthValidator(
            scenario=self,
            operation_name="Notify operational intent details changed",
            auth_target=uss,
            client_scopes=self.utm_auth.scopes,
            valid_scopes=[Scope.StrategicCoordination],
            query_kwargs=dict(
                verb=op.verb,
                url=op.path,
                query_type=QueryType.F3548v21USSNotifyOperationalIntentDetailsChanged,
                participant_id=uss.participant_id,
                json=PutOperationalIntentDetailsParameters(
                    operational_intent_id=str(uuid.uuid4()),
                    subscriptions=[
                        SubscriptionState(
                            subscription_id=str(uuid.uuid4()),
                            notification_index=0,
                        )
                    ],
                ),
            ),
        ).verify_endpoint_authentication()

        if self.utm_auth.adapter.get_sub() == oi_ref.manager:
            self.record_note(
                "Notify operational intent details changed by a non-manager",
                "uss_qualifier is the manager of the operational intent; non-manager check skipped",
            )
            return

        auth_validator = GenericAuthValidator(self, uss, Scope.StrategicCoordination)
        query = auth_validator.query_valid_auth(
            verb=op.verb,
            url=op.path,
            query_type=QueryType.F3548v21USSNotifyOperationalIntentDetailsChanged,
            participant_id=uss.participant_id,
            json=PutOperationalIntentDetailsParameters(
                operational_intent_id=oi_ref.id,
                subscriptions=[
                    SubscriptionState(
                        subscription_id=oi_ref.subscription_id,
                        notification_index=0,
                    )
                ],
            ),
        )
        with self.check(
            "Notify operational intent details changed by a non-manager",
            uss.participant_id,
        ) as check:
            if query.status_code != 403:
                check.record_failed(
                    summary=f"Expected 403, got {query.status_code}",
                    query_timestamps=[query.request.timestamp],
                )
        if query.status_code == 403:
            auth_validator.verify_4xx_response(query)

    def _verify_make_uss_report(self, uss: USSInstance):
        op = OPERATIONS[OperationID.MakeUssReport]
        EndpointAuthValidator(
            scenario=self,
            operation_name="Make USS report",
            auth_target=uss,
            client_scopes=self.utm_auth.scopes,
            test_valid_credentials=True,
            valid_scopes=[
                Scope.StrategicCoordination,
                Scope.ConstraintManagement,
                Scope.ConstraintProcessing,
                Scope.ConformanceMonitoringForSituationalAwareness,
                Scope.AvailabilityArbitration,
            ],
            query_kwargs=dict(
                verb=op.verb,
                url=op.path,
                query_type=QueryType.F3548v21USSMakeUssReport,
                participant_id=uss.participant_id,
                json=ErrorReport(
                    exchange=ExchangeRecord(
                        url=(uss.base_url + op.path),
                        method=op.verb,
                        recorder_role=ExchangeRecordRecorderRole.Client,
                        request_time=Time(value=StringBasedDateTime(arrow.utcnow())),
                        problem="This is a dummy record created by the USS qualifier's authentication tests. This failure is expected.",
                    ),
                ),
            ),
        ).verify_endpoint_authentication()

    def cleanup(self):
        self.begin_cleanup()
        cleanup_flights(
            self,
            [self.tested_uss.client],
            flight_planning_state=self.flight_planning_state,
        )
        self.end_cleanup()
