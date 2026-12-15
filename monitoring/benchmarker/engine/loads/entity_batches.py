import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from random import Random
from typing import Any

from implicitdict import StringBasedDateTime
from loguru import logger

from monitoring.benchmarker.configurations.loads import EntityBatchesLoad
from monitoring.benchmarker.configurations.scenarios import BenchmarkScenarioName
from monitoring.benchmarker.configurations.users import (
    BenchmarkUserName,
    BenchmarkUserSpecification,
)
from monitoring.benchmarker.engine.coordination import Coordinator
from monitoring.benchmarker.engine.operations import ExecutedOperation, record_operation
from monitoring.benchmarker.engine.resource_sampler import ResourceSampler
from monitoring.benchmarker.engine.users.creation import create_entity_batch_user
from monitoring.benchmarker.engine.users.entity_batch import EntityQueue
from monitoring.benchmarker.reports.report import (
    BenchmarkScenarioStepReport,
    ResourceSample,
    StepTerminationReason,
)
from monitoring.uss_qualifier.resources.definitions import ResourceID


async def run_entity_batches_load(
    load: EntityBatchesLoad,
    user_specs_map: dict[BenchmarkUserName, BenchmarkUserSpecification],
    resource_pool: dict[ResourceID, Any],
    executor: ThreadPoolExecutor,
    coordinator: Coordinator,
    scenario_name: BenchmarkScenarioName,
    record_query_details: bool,
) -> tuple[
    list[ExecutedOperation], list[BenchmarkScenarioStepReport], list[ResourceSample]
]:
    if load.user_type not in user_specs_map:
        raise ValueError(
            f"User type '{load.user_type}' for entity_batches.user_type not found in configuration.user_types"
        )
    user_spec = user_specs_map[load.user_type]

    loop = asyncio.get_running_loop()
    random = Random(load.random_seed) if load.random_seed else Random()
    operations: list[ExecutedOperation] = []
    steps: list[BenchmarkScenarioStepReport] = []
    samples: list[ResourceSample] = []
    queue = EntityQueue(tokens=asyncio.Queue())
    stop_event = asyncio.Event()

    def record(op: ExecutedOperation) -> None:
        record_operation(op, operations, record_query_details)

    sampler = (
        await loop.run_in_executor(executor, ResourceSampler, load.resource_sampling)
        if load.resource_sampling
        else None
    )

    async def take_sample(at_rest: bool) -> None:

        if not sampler:
            return

        t = datetime.now(UTC)
        operations = queue.operations
        stored = queue.stored
        containers = await loop.run_in_executor(executor, sampler.sample, at_rest)
        samples.append(
            ResourceSample(
                time=StringBasedDateTime(t),
                operations=operations,
                stored=stored,
                at_rest=at_rest,
                containers=containers,
            )
        )

    async def sample_periodically() -> None:

        if not load.resource_sampling:
            return

        period_s = load.resource_sampling.period.timedelta.total_seconds()
        while True:
            await asyncio.sleep(period_s)
            await take_sample(False)

    user_tasks = []
    for i in range(load.users):
        user = create_entity_batch_user(
            f"{user_spec.name}_{i + 1}",
            user_spec,
            resource_pool,
            executor,
            coordinator,
            record,
            Random(random.randint(0, 1 << 30)),
            queue,
        )
        user_tasks.append(asyncio.create_task(user.run_workflow(stop_event)))
    logger.info(
        f"Scenario '{scenario_name}': {load.users} users creating{' then deleting' if load.delete_all else ''} entities in {load.batches} batches of {load.batch_size}"
    )

    periodic = None
    try:
        if sampler:
            await take_sample(True)
            periodic = asyncio.create_task(sample_periodically())

        phases = []
        for cycle in range(load.cycles):
            phases.append((cycle, "Create"))
            if load.delete_all:
                phases.append((cycle, "Delete"))
        for cycle, phase in phases:
            for batch in range(load.batches):
                t_start = datetime.now(UTC)
                if phase == "Create":
                    tokens = [True] * load.batch_size
                else:
                    tokens = queue.created[: load.batch_size]
                    del queue.created[: load.batch_size]
                for token in tokens:
                    queue.tokens.put_nowait(token)
                join = asyncio.create_task(queue.tokens.join())
                done, _ = await asyncio.wait(
                    [join, *user_tasks], return_when=asyncio.FIRST_COMPLETED
                )
                if join not in done:
                    join.cancel()
                    raise RuntimeError(
                        f"A user stopped during {phase.lower()} batch {batch} of scenario '{scenario_name}'"
                    )
                t_end = datetime.now(UTC)
                steps.append(
                    BenchmarkScenarioStepReport(
                        load_factor=queue.operations,
                        start_time=StringBasedDateTime(t_start),
                        throughput_stability_time=StringBasedDateTime(t_start),
                        end_time=StringBasedDateTime(t_end),
                        termination_reason=StepTerminationReason.Completed,
                    )
                )
                logger.info(
                    f"Cycle {cycle + 1}/{load.cycles} {phase.lower()} batch {batch + 1}/{load.batches} done in {(t_end - t_start).total_seconds():.1f}s, {queue.stored} stored"
                )

                if load.settle:
                    await asyncio.sleep(load.settle.timedelta.total_seconds())
                if periodic and periodic.done():
                    periodic.result()
                if sampler:
                    await take_sample(True)
    finally:
        if periodic:
            periodic.cancel()
        while not queue.tokens.empty():
            queue.tokens.get_nowait()
        for _ in user_tasks:
            queue.tokens.put_nowait(None)
        await asyncio.gather(*user_tasks, return_exceptions=True)

    return operations, steps, samples
