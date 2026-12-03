import gc
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from monitoring.benchmarker.configurations.loads import (
    BenchmarkLoadSpecification,
)
from monitoring.benchmarker.configurations.scenarios import BenchmarkScenarioName
from monitoring.benchmarker.configurations.users import (
    BenchmarkUserName,
    BenchmarkUserSpecification,
)
from monitoring.benchmarker.engine.coordination import Coordinator
from monitoring.benchmarker.engine.loads.entity_batches import run_entity_batches_load
from monitoring.benchmarker.engine.loads.user_ramp.user_ramp import run_user_ramp_load
from monitoring.benchmarker.engine.loads.user_search.user_search import (
    run_user_search_load,
)
from monitoring.benchmarker.engine.operations import ExecutedOperation
from monitoring.benchmarker.reports.report import (
    BenchmarkScenarioStepReport,
    CleanupReport,
    ResourceSample,
)
from monitoring.uss_qualifier.resources.definitions import ResourceID


async def run_scenario_load(
    load_spec: BenchmarkLoadSpecification,
    user_specs_map: dict[BenchmarkUserName, BenchmarkUserSpecification],
    resource_pool: dict[ResourceID, Any],
    executor: ThreadPoolExecutor,
    coordinator: Coordinator,
    scenario_name: BenchmarkScenarioName,
    record_query_details: bool,
) -> tuple[
    list[ExecutedOperation],
    list[BenchmarkScenarioStepReport],
    CleanupReport | None,
    list[ResourceSample] | None,
]:
    """Execute a scenario load."""
    gc.disable()
    try:
        if load_spec.user_ramp:
            return *await run_user_ramp_load(
                load_spec.user_ramp,
                user_specs_map,
                resource_pool,
                executor,
                coordinator,
                scenario_name,
                record_query_details,
            ), None
        elif load_spec.user_search:
            return *await run_user_search_load(
                load_spec.user_search,
                user_specs_map,
                resource_pool,
                executor,
                coordinator,
                scenario_name,
                record_query_details,
            ), None
        elif load_spec.entity_batches:
            operations, steps, samples = await run_entity_batches_load(
                load_spec.entity_batches,
                user_specs_map,
                resource_pool,
                executor,
                coordinator,
                scenario_name,
                record_query_details,
            )
            return operations, steps, None, samples
        else:
            raise NotImplementedError(
                f"Load specification '{load_spec.name}' does not specify any supported load type"
            )
    finally:
        gc.unfreeze()
        gc.enable()
