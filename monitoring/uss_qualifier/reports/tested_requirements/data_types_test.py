import arrow
from implicitdict import StringBasedDateTime
from lxml import html

from monitoring.uss_qualifier.reports import jinja_env, report
from monitoring.uss_qualifier.reports.tested_requirements import data_types
from monitoring.uss_qualifier.reports.tested_requirements.breakdown import (
    _populate_breakdown_with_scenario_report,
)
from monitoring.uss_qualifier.reports.tested_requirements.summaries import (
    compute_overall_status,
)
from monitoring.uss_qualifier.requirements.definitions import RequirementID


# This test is AI-generated and has not been closely inspected by a human.
def test_skip_is_distinct_from_not_tested_but_not_a_pass():
    now = StringBasedDateTime(arrow.utcnow())
    participant = report.ParticipantID("test-participant")
    req_id = RequirementID("interuss.uss_qualifier.unit_test.REQ001")
    skipped = report.SkippedCheck(
        name="Skipped check",
        timestamp=now,
        participants=[participant],
        requirements=[req_id],
    )
    step = report.TestStepReport(
        name="Step",
        documentation_url="",
        start_time=now,
        passed_checks=[],
        failed_checks=[],
        skipped_checks=[skipped],
    )
    scenario = report.TestScenarioReport(
        name="Scenario",
        scenario_type="test.scenario",
        documentation_url="",
        start_time=now,
        cases=[],
        cleanup=step,
    )
    breakdown = data_types.TestedBreakdown(packages=[])
    _populate_breakdown_with_scenario_report(
        breakdown, scenario, [], [participant], {req_id}
    )

    [package] = breakdown.packages
    [requirement] = package.requirements
    [check] = requirement.checks
    assert check.result == "Skipped"
    assert check.passes == check.failures == check.findings == 0
    assert requirement.status == data_types.TestedRequirementStatus.NotTested

    never_run = data_types.TestedCheck(
        name="Never run", url="", has_todo=True, is_finding_acceptable=False
    )
    assert never_run.result == "Not tested"

    requirement.scenarios[0].cases[0].steps[0].checks.append(never_run)
    template = jinja_env.get_template(
        "tested_requirements/participant_tested_requirements.html"
    )
    page = html.fromstring(
        template.render(
            participant_id=participant,
            breakdown=breakdown,
            test_run=data_types.TestRunInformation(
                test_run_id="fixture", baseline="fixture", environment="fixture"
            ),
            overall_status=compute_overall_status(breakdown),
            ParticipantVerificationStatus=data_types.ParticipantVerificationStatus,
            system_version=None,
            anchor_name_of=lambda name: name,
        )
    )
    for name, expected in [("Skipped check", "Skipped"), ("Never run", "Not tested")]:
        [row] = page.xpath("//tr[normalize-space(td[last()])=$name]", name=name)
        assert expected in [cell.text_content().strip() for cell in row.xpath("./td")]
    assert compute_overall_status(breakdown) == (
        data_types.ParticipantVerificationStatus.NotFullyVerified
    )

    check.passes += 1
    assert check.result == "Pass"
    assert requirement.status == data_types.TestedRequirementStatus.Pass
