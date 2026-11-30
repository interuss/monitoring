from datetime import datetime, timedelta

from uas_standards.astm.f3548.v21.api import (
    EntityID,
    OperationalIntentReference,
    OperationalIntentState,
    PutOperationalIntentReferenceParameters,
    SubscriptionID,
)
from uas_standards.astm.f3548.v21.constants import Scope

from monitoring.monitorlib.fetch import QueryError
from monitoring.monitorlib.ids import register_resource_type
from monitoring.uss_qualifier.resources import PlanningAreaResource
from monitoring.uss_qualifier.resources.astm.f3548.v21.dss import (
    DSSInstance,
    DSSInstanceResource,
)
from monitoring.uss_qualifier.resources.communications import ClientIdentityResource
from monitoring.uss_qualifier.resources.interuss.id_generator import IDGeneratorResource
from monitoring.uss_qualifier.scenarios.astm.utm.asset_claims import (
    DSS_AVAILABILITY_FOR_PLANNING,
)
from monitoring.uss_qualifier.scenarios.astm.utm.dss import test_step_fragments
from monitoring.uss_qualifier.scenarios.astm.utm.dss.fragments.oir import (
    crud as oir_fragments,
)
from monitoring.uss_qualifier.scenarios.astm.utm.dss.validators.oir_validator import (
    OIRValidator,
)
from monitoring.uss_qualifier.scenarios.scenario import (
    PendingCheck,
    TestScenario,
    requires_asset_claims,
)
from monitoring.uss_qualifier.suites.suite import ExecutionContext


@requires_asset_claims(DSS_AVAILABILITY_FOR_PLANNING)
class OIRSimple(TestScenario):
    """
    A scenario that checks that Operational Intent references cannot be deleted with the incorrect OVN.

    TODO:
     - enrich with test case to mutate with incorrect OVN (planned via #760)
     - enrich with test case to delete with previous OVN (after mutation: add after #760)
    """

    OIR_TYPE = register_resource_type(396, "Operational Intent Reference")

    _dss: DSSInstance

    _oir_id: EntityID

    # Keep track of the current OIR state
    _current_oir: OperationalIntentReference | None
    _current_oir_params: PutOperationalIntentReferenceParameters | None
    _expected_manager: str
    _planning_area: PlanningAreaResource

    def __init__(
        self,
        dss: DSSInstanceResource,
        id_generator: IDGeneratorResource,
        client_identity: ClientIdentityResource,
        planning_area: PlanningAreaResource,
    ):
        """
        Args:
            dss: dss to test
            id_generator: will let us generate specific identifiers
            client_identity: Provides the identity of the client that will be used to create the OIRs
            planning_area: An Area to use for the tests. It should be an area for which the DSS is responsible,
                 but has no other requirements.
        """
        super().__init__()
        scopes = {
            Scope.StrategicCoordination: "create and delete operational intent references"
        }
        # This is an UTMClientSession
        self._dss = dss.get_instance(scopes)
        self._pid = [self._dss.participant_id]

        self._oir_id = id_generator.id_factory.make_id(self.OIR_TYPE)

        self._expected_manager = client_identity.subject()

        self._planning_area = planning_area

    def run(self, context: ExecutionContext):
        self.begin_test_scenario(context)
        self.begin_test_case("Setup")
        self._ensure_clean_workspace()
        self.end_test_case()

        self.begin_test_case("Create and Delete OIR")
        self._step_create_oir()
        # This is an explicit deletion test (not a cleanup)
        self._step_delete_oir(is_cleanup=False)
        self.end_test_case()

        self.begin_test_case("Deletion requires correct OVN")
        self._step_create_oir()
        self._step_attempt_delete_missing_ovn()
        self._step_attempt_delete_incorrect_ovn()
        self._step_delete_oir()
        self.end_test_case()

        self.begin_test_case("Mutation requires correct OVN")
        self._step_create_oir()
        self._step_attempt_mutation_missing_ovn()
        self._step_attempt_mutation_incorrect_ovn()
        self._step_attempt_mutation_correct_ovn()
        self._step_delete_oir()
        self.end_test_case()

        self.begin_test_case("Search OIR by time bounds")
        oir_start = datetime.now().astimezone() + timedelta(minutes=20)
        oir_end = oir_start + timedelta(minutes=60)
        self._step_create_oir(oir_start, oir_end)
        self._step_search_oir_by_time_bounds(oir_start, oir_end)
        self._step_delete_oir()
        self.end_test_case()

        self.end_test_scenario()

    def _step_attempt_delete_missing_ovn(self):
        self.begin_test_step("Attempt deletion with missing OVN")

        with self.check(
            "Request to delete OIR with empty OVN fails", self._pid
        ) as check:
            try:
                _, _, q = self._dss.delete_op_intent(self._oir_id, "")
                self.record_query(q)
                # We don't expect to reach this point:
                check.record_failed(
                    summary="OIR Deletion with empty OVN was not expected to succeed",
                    details=f"Was expecting an HTTP 400, 404 or 409 response because of an empty OVN, but got {q.status_code}",
                    query_timestamps=[q.request.timestamp],
                )
            except QueryError as qe:
                self.record_queries(qe.queries)
                # An empty OVN can be seen as:
                # an incorrect parameter (400), a reference to a non-existing entity (404) as well as a conflict (409)
                if qe.cause_status_code not in [400, 404, 409]:
                    check.record_failed(
                        summary="OIR Deletion with empty OVN failed for unexpected reason",
                        details=f"Was expecting an HTTP 400, 404 or 409 response because of an empty OVN, but got {qe.cause_status_code}: {qe.msg}",
                        query_timestamps=qe.query_timestamps,
                    )

        self.end_test_step()

    def _step_attempt_delete_incorrect_ovn(self):
        self.begin_test_step("Attempt deletion with incorrect OVN")

        with self.check(
            "Request to delete OIR with incorrect OVN fails", self._pid
        ) as check:
            try:
                _, _, q = self._dss.delete_op_intent(
                    self._oir_id, "ThisIsAnIncorrectOVN"
                )
                self.record_query(q)
                # We don't expect to reach this point:
                check.record_failed(
                    summary="OIR Deletion with incorrect OVN was not expected to succeed",
                    details=f"Was expecting an HTTP 409 response because of an incorrect OVN, but got {q.status_code}",
                    query_timestamps=[q.request.timestamp],
                )
            except QueryError as qe:
                self.record_queries(qe.queries)
                # The spec explicitly requests a 409 response code for incorrect OVNs.
                if qe.cause_status_code != 409:
                    check.record_failed(
                        summary="OIR Deletion with incorrect OVN failed for unexpected reason",
                        details=f"Was expecting an HTTP 409 response because of an incorrect OVN, but got {qe.cause_status_code}: {qe.msg}",
                        query_timestamps=qe.query_timestamps,
                    )

        self.end_test_step()

    def _step_attempt_mutation_missing_ovn(self):
        self.begin_test_step("Attempt mutation with missing OVN")

        oir_params = self._test_params_for_current_time()
        with self.check(
            "Request to mutate OIR with empty OVN fails", self._pid
        ) as check:
            try:
                _, _, query = self._dss.put_op_intent(
                    extents=oir_params.extents,
                    key=oir_params.key,
                    state=oir_params.state,
                    base_url=oir_params.uss_base_url,
                    oi_id=self._oir_id,
                    ovn="",
                )
                self.record_query(query)
                # We don't expect to reach this point:
                check.record_failed(
                    summary="OIR Mutation with missing OVN was not expected to succeed",
                    details=f"Was expecting an HTTP 400, 404 or 409 response because of a missing OVN, but got {query.status_code}",
                    query_timestamps=[query.request.timestamp],
                )
            except QueryError as qe:
                self.record_queries(qe.queries)
                # An empty OVN can be seen as:
                # an incorrect parameter (400), a reference to a non-existing entity (404) as well as a conflict (409)
                if qe.cause_status_code not in [400, 404, 409]:
                    check.record_failed(
                        summary="OIR Mutation with missing OVN failed for unexpected reason",
                        details=f"Was expecting an HTTP 400, 404 or 409 response because of a missing OVN, but got {qe.cause_status_code}: {qe.msg}",
                        query_timestamps=qe.query_timestamps,
                    )
        self.end_test_step()

    def _step_attempt_mutation_incorrect_ovn(self):
        self.begin_test_step("Attempt mutation with incorrect OVN")

        oir_params = self._test_params_for_current_time()
        with self.check(
            "Request to mutate OIR with incorrect OVN fails", self._pid
        ) as check:
            try:
                _, _, query = self._dss.put_op_intent(
                    extents=oir_params.extents,
                    key=oir_params.key,
                    state=oir_params.state,
                    base_url=oir_params.uss_base_url,
                    oi_id=self._oir_id,
                    ovn="ThisIsAnIncorrectOVN",
                )
                self.record_query(query)
                # We don't expect to reach this point:
                check.record_failed(
                    summary="OIR Mutation with incorrect OVN was not expected to succeed",
                    details=f"Was expecting an HTTP 409 response because of an incorrect OVN, but got {query.status_code}",
                    query_timestamps=[query.request.timestamp],
                )
            except QueryError as qe:
                self.record_queries(qe.queries)
                # The spec explicitly requests a 409 response code for incorrect OVNs.
                if qe.cause_status_code != 409:
                    check.record_failed(
                        summary="OIR Mutation with incorrect OVN failed for unexpected reason",
                        details=f"Was expecting an HTTP 409 response because of an incorrect OVN, but got {qe.cause_status_code}: {qe.msg}",
                        query_timestamps=qe.query_timestamps,
                    )

        self.end_test_step()

    def _step_attempt_mutation_correct_ovn(self):
        self.begin_test_step("Attempt mutation with correct OVN")

        self._current_oir_params = self._test_params_for_current_time()
        self._current_oir_params.uss_base_url = (
            self._current_oir_params.uss_base_url + "?correct-ovn-mutation=true"
        )
        mutated_oir, _, q = oir_fragments.update_oir_query(
            scenario=self,
            dss=self._dss,
            oir_id=self._oir_id,
            oir_params=self._current_oir_params,
            ovn=self._current_oir.ovn,
        )

        with self.check(
            "Mutate operational intent reference response content is correct", self._pid
        ) as check:
            self._oir_validator(check).validate_mutated_oir(
                self._oir_id, q, self._current_oir.ovn, self._current_oir.version
            )

        self._current_oir = mutated_oir

        self.end_test_step()

    def _step_create_oir(
        self, time_start: datetime | None = None, time_end: datetime | None = None
    ):
        self.begin_test_step("Create OIR")
        self._current_oir_params = self._default_oir_params(
            subscription_id=None, time_start=time_start, time_end=time_end
        )
        self._current_oir, _, q = oir_fragments.create_oir_query(
            scenario=self,
            dss=self._dss,
            oir_id=self._oir_id,
            oir_params=self._current_oir_params,
        )
        with self.check(
            "Create operational intent reference response content is correct", self._pid
        ) as check:
            self._oir_validator(check).validate_created_oir(self._oir_id, q)
        self.end_test_step()

    def _step_search_oir_by_time_bounds(self, oir_start: datetime, oir_end: datetime):
        self.begin_test_step("Search OIR by time bounds")

        for check_name, time_start, time_end, expected in [
            (
                "OIR is found when searching from before its end",
                oir_end - timedelta(minutes=1),
                None,
                True,
            ),
            (
                "OIR is not found when searching from after its end",
                oir_end + timedelta(minutes=1),
                None,
                False,
            ),
            (
                "OIR is found when searching up to after its start",
                None,
                oir_start + timedelta(minutes=1),
                True,
            ),
            (
                "OIR is not found when searching up to before its start",
                None,
                oir_start - timedelta(minutes=10),
                False,
            ),
        ]:
            with self.check(check_name, self._pid) as check:
                try:
                    oirs, q = self._dss.find_op_intent(
                        self._planning_area.resolved_volume4d_with_times(
                            time_start, time_end
                        ).to_f3548v21()
                    )
                    self.record_query(q)
                except QueryError as qe:
                    self.record_queries(qe.queries)
                    check.record_failed(
                        summary="Failed to search for operational intent references",
                        details=f"Search failed with error code {qe.cause_status_code}: {qe.msg}",
                        query_timestamps=qe.query_timestamps,
                    )
                    continue
                if (self._oir_id in [oir.id for oir in oirs]) != expected:
                    check.record_failed(
                        summary=f"OIR {self._oir_id} was {'not ' if expected else ''}found by the search",
                        details=f"OIR spans from {oir_start} to {oir_end}, search spanned from {time_start} to {time_end}",
                        query_timestamps=[q.request.timestamp],
                    )

        self.end_test_step()

    def _delete_oir(self, oir_id: EntityID, ovn: str):
        del_oir, _, q = oir_fragments.delete_oir_query(
            scenario=self, dss=self._dss, oir_id=oir_id, ovn=ovn
        )

        with self.check(
            "Delete operational intent reference response content is correct", self._pid
        ) as check:
            self._oir_validator(check).validate_deleted_oir(
                oir_id, q, ovn, self._current_oir.version
            )

        self._current_oir_params = None
        self._current_oir = None

    def _step_delete_oir(self, is_cleanup: bool = True):
        if is_cleanup:
            self.begin_test_step("Cleanup OIR")
        else:
            self.begin_test_step("Delete OIR")
        self._delete_oir(self._oir_id, self._current_oir.ovn)
        self.end_test_step()

    def _ensure_clean_workspace(self):
        self.begin_test_step("Cleanup OIRs")
        self._clean_all_oirs()
        self.end_test_step()

    def _clean_all_oirs(self):
        # Delete any active OIR we might own
        vol = self._planning_area.resolved_volume4d_with_times(None, None)
        test_step_fragments.cleanup_active_oirs(
            self,
            self._dss,
            vol.to_f3548v21(),
            self._expected_manager,
        )

        # Make sure the OIR IDs we are going to use are available
        test_step_fragments.cleanup_op_intent(self, self._dss, self._oir_id)

        self._current_oir = None

    def cleanup(self):
        self.begin_cleanup()
        self._clean_all_oirs()
        self.end_cleanup()

    def _test_params_for_current_time(self):
        return self._planning_area.get_new_operational_intent_ref_params(
            key=[],
            state=OperationalIntentState.Accepted,
            uss_base_url=self._planning_area.specification.get_base_url(),
            time_start=datetime.now() - timedelta(seconds=10),
            time_end=datetime.now() + timedelta(minutes=20),
            subscription_id=None,
        )

    def _default_oir_params(
        self,
        subscription_id: SubscriptionID | None,
        time_start: datetime | None = None,
        time_end: datetime | None = None,
    ) -> PutOperationalIntentReferenceParameters:
        return self._planning_area.get_new_operational_intent_ref_params(
            key=[],
            state=OperationalIntentState.Accepted,
            uss_base_url=self._planning_area.specification.get_base_url(),
            time_start=time_start or datetime.now() - timedelta(seconds=10),
            time_end=time_end or datetime.now() + timedelta(minutes=20),
            subscription_id=subscription_id,
        )

    def _oir_validator(self, main_check: PendingCheck) -> OIRValidator:
        return OIRValidator(
            main_check=main_check,
            scenario=self,
            expected_manager=self._expected_manager,
            participant_id=self._pid,
            oir_params=self._current_oir_params,
        )
