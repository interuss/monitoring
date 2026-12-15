import asyncio
from concurrent.futures import ThreadPoolExecutor

from loguru import logger

from monitoring.benchmarker.configurations.actions.action import BenchmarkActionName
from monitoring.benchmarker.configurations.configuration import BenchmarkConfiguration
from monitoring.benchmarker.engine.actions.actions import run_scenario_actions
from monitoring.benchmarker.engine.coordination import Coordinator
from monitoring.benchmarker.engine.loads.loads import run_scenario_load
from monitoring.benchmarker.engine.operations import (
    group_operations,
)
from monitoring.benchmarker.engine.resources import instantiate_resources
from monitoring.benchmarker.engine.users.creation import enumerate_coordination_groups
from monitoring.benchmarker.reports.report import (
    BenchmarkReport,
    BenchmarkRunReport,
    BenchmarkScenarioReport,
)
from monitoring.monitorlib.versioning import get_code_version, get_commit_hash


class BenchmarkAborted(Exception):
    """Benchmark execution failed before completing all scenarios."""

    report: BenchmarkRunReport
    """Report containing the scenarios completed before the failure."""

    def __init__(self, report: BenchmarkRunReport):
        super().__init__(
            f"Benchmark aborted after {len(report.report.scenarios)} completed scenario(s)"
        )
        self.report = report


async def _run_benchmark_async(
    config: BenchmarkConfiguration,
    codebase_version: str,
    commit_hash: str,
    output_dir: str = "output",
) -> BenchmarkRunReport:
    logger.info("Instantiating declared resources...")
    resource_pool = instantiate_resources(config)

    user_specs_map = {u.name: u for u in config.user_types}
    loads_map = {load.name: load for load in config.loads}

    max_io_threads = 400
    executor = ThreadPoolExecutor(
        max_workers=max_io_threads, thread_name_prefix="benchmarker_io_"
    )

    scenarios_reports: list[BenchmarkScenarioReport] = []

    action_list = config.actions if config.actions else []
    action_specs = {action_spec.name: action_spec for action_spec in action_list}
    action_invocations: dict[BenchmarkActionName, int] = {}

    coordination_groups = list(enumerate_coordination_groups(config.user_types))
    coordinator = Coordinator(coordination_groups)

    try:
        # Run benchmark setup actions
        config_setup_actions = config.setup_actions
        run_scenario_actions(
            config_setup_actions,
            action_specs,
            action_invocations,
            config,
            scenarios_reports,
            output_dir,
            codebase_version,
            commit_hash,
            resource_pool,
        )

        for scenario_spec in config.scenarios:
            logger.info(
                f"========== Starting Scenario '{scenario_spec.name}' =========="
            )

            # Run setup actions
            setup_actions = scenario_spec.setup
            run_scenario_actions(
                setup_actions,
                action_specs,
                action_invocations,
                config,
                scenarios_reports,
                output_dir,
                codebase_version,
                commit_hash,
                resource_pool,
            )

            # Run load
            if scenario_spec.load not in loads_map:
                raise ValueError(
                    f"Scenario load '{scenario_spec.load}' not defined in configuration.loads"
                )
            load_spec = loads_map[scenario_spec.load]
            (
                scenario_ops,
                scenario_steps,
                cleanup,
                resource_samples,
            ) = await run_scenario_load(
                load_spec,
                user_specs_map,
                resource_pool,
                executor,
                coordinator,
                scenario_spec.name,
                scenario_spec.record_query_details,
            )

            # Generate and record scenario report
            scenario_report = BenchmarkScenarioReport(
                operations=group_operations(scenario_ops),
                steps=scenario_steps,
                cleanup=cleanup,
            )
            if resource_samples is not None:
                scenario_report.resource_samples = resource_samples
            if "metadata" in scenario_spec:
                scenario_report.metadata = (
                    dict(scenario_spec.metadata)
                    if scenario_spec.metadata is not None
                    else None
                )
            scenarios_reports.append(scenario_report)

            # Run teardown actions
            teardown_actions = scenario_spec.teardown
            run_scenario_actions(
                teardown_actions,
                action_specs,
                action_invocations,
                config,
                scenarios_reports,
                output_dir,
                codebase_version,
                commit_hash,
                resource_pool,
            )

            logger.info(
                f"========== Completed Scenario '{scenario_spec.name}' =========="
            )
    except Exception as e:
        raise BenchmarkAborted(
            BenchmarkRunReport(
                codebase_version=codebase_version,
                commit_hash=commit_hash,
                configuration=config,
                report=BenchmarkReport(scenarios=scenarios_reports),
            )
        ) from e
    finally:
        try:
            # Run benchmark teardown actions
            config_teardown_actions = config.teardown_actions
            run_scenario_actions(
                config_teardown_actions,
                action_specs,
                action_invocations,
                config,
                scenarios_reports,
                output_dir,
                codebase_version,
                commit_hash,
                resource_pool,
            )
        finally:
            executor.shutdown(wait=True)

    run_report = BenchmarkRunReport(
        codebase_version=codebase_version,
        commit_hash=commit_hash,
        configuration=config,
        report=BenchmarkReport(scenarios=scenarios_reports),
    )

    return run_report


def run_benchmark(
    config: BenchmarkConfiguration, output_dir: str = "output"
) -> BenchmarkRunReport:
    """Execute the benchmarker engine for the provided configuration and return the resulting report."""
    codebase_version = get_code_version()
    commit_hash = get_commit_hash()
    return asyncio.run(
        _run_benchmark_async(config, codebase_version, commit_hash, output_dir)
    )
