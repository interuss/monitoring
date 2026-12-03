import asyncio
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from random import Random
from typing import Any

import s2sphere
from implicitdict import StringBasedDateTime
from uas_standards.astm.f3548.v21 import api
from uas_standards.astm.f3548.v21.constants import Scope

from monitoring.benchmarker.configurations.user.astm.dss import ASTMDSSSelectionStrategy
from monitoring.benchmarker.configurations.users import BenchmarkUserSpecification
from monitoring.benchmarker.engine.coordination import Coordinator
from monitoring.benchmarker.engine.operations import ExecutedOperation
from monitoring.benchmarker.engine.users.entity_batch import (
    EntityBatchUser,
    EntityQueue,
)
from monitoring.monitorlib.fetch import QueryError
from monitoring.monitorlib.testing import make_fake_url
from monitoring.uss_qualifier.resources.astm.f3548.v21.dss import (
    DSSInstance,
    DSSInstanceResource,
    DSSInstancesResource,
)
from monitoring.uss_qualifier.resources.definitions import ResourceID


class OpIntentInserterUser(EntityBatchUser):
    def __init__(
        self,
        user_id: str,
        user_spec: BenchmarkUserSpecification,
        resource_pool: dict[ResourceID, Any],
        executor: ThreadPoolExecutor,
        coordinator: Coordinator,
        record_operation: Callable[[ExecutedOperation], None],
        random: Random,
        queue: EntityQueue,
    ):
        if not user_spec.op_intent_inserter:
            raise ValueError(
                f"User specification '{user_spec.name}' has no op_intent_inserter definition"
            )
        super().__init__(
            user_id,
            user_spec.name,
            executor,
            coordinator,
            record_operation,
            queue,
            user_spec.op_intent_inserter.max_attempts,
        )
        self.spec = user_spec.op_intent_inserter
        self.random = random

        scopes_required = {
            Scope.StrategicCoordination.value: "inserting operational intent references",
        }
        self.dss_instances: list[DSSInstance] = []
        for res_id in self.spec.dss_pool:
            if res_id not in resource_pool:
                raise ValueError(
                    f"Resource '{res_id}' in op_intent_inserter.dss_pool not found in resource pool"
                )
            res = resource_pool[res_id]
            if isinstance(res, DSSInstancesResource):
                for dss_instance_res in res.dss_instances:
                    self.dss_instances.append(
                        dss_instance_res.get_instance(scopes_required)
                    )
            elif isinstance(res, DSSInstanceResource):
                self.dss_instances.append(res.get_instance(scopes_required))
            else:
                raise ValueError(
                    f"Resource '{res_id}' is not a uss_qualifier.resources.astm.f3548.v21.dss.DSSInstanceResource nor uss_qualifier.resources.astm.f3548.v21.dss.DSSInstancesResource"
                )
        if not self.dss_instances:
            raise ValueError(
                f"No SCD DSS instances resolved from op_intent_inserter.dss_pool for user '{user_id}'"
            )
        self.dss_selection_strategy = (
            self.spec.dss_selection_strategy or ASTMDSSSelectionStrategy.First
        )

        cell_id = s2sphere.CellId.from_lat_lng(
            s2sphere.LatLng.from_degrees(self.spec.origin.lat, self.spec.origin.lng)
        ).parent(self.spec.s2_level)
        if not cell_id:
            raise ValueError("Unable to find cell")
        self.cell_centers: list[s2sphere.LatLng] = []
        for _ in range(self.spec.s2_cells):
            self.cell_centers.append(
                s2sphere.LatLng.from_point(s2sphere.Cell(cell_id).get_center())
            )
            cell_id = cell_id.next()

    def _select_dss_instance(self) -> DSSInstance:
        if self.dss_selection_strategy == ASTMDSSSelectionStrategy.First:
            return self.dss_instances[0]
        elif self.dss_selection_strategy == ASTMDSSSelectionStrategy.Random:
            return self.random.choice(self.dss_instances)
        else:
            raise NotImplementedError(
                f"Unsupported DSS selection strategy `{self.dss_selection_strategy}`"
            )

    def _extents(self, slot: int) -> list[api.Volume4D]:
        center = self.cell_centers[slot % len(self.cell_centers)]
        lat = center.lat().degrees
        lng = center.lng().degrees
        h = self.spec.footprint_deg / 2
        lower = (
            self.spec.altitude_base_m
            + (slot // len(self.cell_centers)) * self.spec.altitude_step_m
        )
        t_start = datetime.now(UTC) + self.spec.start_after.timedelta
        return [
            api.Volume4D(
                volume=api.Volume3D(
                    outline_polygon=api.Polygon(
                        vertices=[
                            api.LatLngPoint(lat=lat - h, lng=lng - h),
                            api.LatLngPoint(lat=lat + h, lng=lng - h),
                            api.LatLngPoint(lat=lat + h, lng=lng + h),
                            api.LatLngPoint(lat=lat - h, lng=lng + h),
                        ]
                    ),
                    altitude_lower=api.Altitude(value=lower),
                    altitude_upper=api.Altitude(
                        value=lower + self.spec.altitude_step_m / 2
                    ),
                ),
                time_start=api.Time(value=StringBasedDateTime(t_start)),
                time_end=api.Time(
                    value=StringBasedDateTime(t_start + self.spec.duration.timedelta)
                ),
            )
        ]

    async def _get(self, oi_id: str) -> tuple[str, str] | None:
        for _ in range(self.spec.max_attempts):
            await asyncio.sleep(self.spec.retry_delay.timedelta.total_seconds())
            try:
                ref, query = await self.run_sync_client_call(
                    self._select_dss_instance().get_op_intent_reference, oi_id
                )
                self.record_query(query)
                return ref.id, ref.ovn
            except QueryError as e:
                for q in e.queries:
                    self.record_query(q, q.status_code == 404)
                if e.queries and e.queries[0].status_code == 404:
                    return None
        raise RuntimeError(
            f"{self.user_id} could not determine whether operational intent reference {oi_id} exists after {self.spec.max_attempts} attempts"
        )

    async def create_entity(self) -> tuple[str, str] | None:
        oi_id = str(uuid.uuid4())
        try:
            ref, _, query = await self.run_sync_client_call(
                self._select_dss_instance().put_op_intent,
                extents=self._extents(next(self.queue.sequence)),
                key=[],
                state=api.OperationalIntentState.Accepted,
                base_url=make_fake_url(),
                oi_id=oi_id,
                force_no_implicit_subscription=True,
            )
            self.record_query(query)
            return ref.id, ref.ovn
        except QueryError as e:
            for q in e.queries:
                self.record_query(q)
        return await self._get(oi_id)

    async def delete_entity(self, entity: tuple[str, str]) -> bool:
        oi_id, ovn = entity
        try:
            _, _, query = await self.run_sync_client_call(
                self._select_dss_instance().delete_op_intent, id=oi_id, ovn=ovn
            )
            self.record_query(query)
            return True
        except QueryError as e:
            for q in e.queries:
                self.record_query(q, q.status_code == 404)
            if e.queries and e.queries[0].status_code == 404:
                return True
        await asyncio.sleep(self.spec.retry_delay.timedelta.total_seconds())
        return False
