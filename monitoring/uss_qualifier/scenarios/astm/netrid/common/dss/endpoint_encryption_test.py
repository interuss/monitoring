import socket
import ssl
from threading import Thread
from unittest.mock import MagicMock

import pytest

from monitoring.monitorlib.rid import RIDVersion
from monitoring.uss_qualifier.reports.report import TestStepReport as _TestStepReport
from monitoring.uss_qualifier.resources.astm.f3411.dss import DSSInstanceResource
from monitoring.uss_qualifier.resources.interuss.datastore.datastore import (
    self_signed_certificate,
)
from monitoring.uss_qualifier.scenarios.astm.netrid.v19.dss import (
    EndpointEncryption as EndpointEncryptionV19,
)
from monitoring.uss_qualifier.scenarios.astm.netrid.v22a.dss import (
    EndpointEncryption as EndpointEncryptionV22a,
)
from monitoring.uss_qualifier.scenarios.definitions import (
    TestScenarioDeclaration as _TestScenarioDeclaration,
)
from monitoring.uss_qualifier.suites.suite import ExecutionContext

SCENARIOS = [
    (EndpointEncryptionV19, RIDVersion.f3411_19),
    (EndpointEncryptionV22a, RIDVersion.f3411_22a),
]


def _run_step(scenario_type, rid_version: RIDVersion, port: int) -> _TestStepReport:
    dss = MagicMock(
        participant_id="dss",
        rid_version=rid_version,
        base_url=f"https://127.0.0.1:{port}",
    )
    scenario = scenario_type(DSSInstanceResource.from_dss_instance(dss, "test"))
    scenario.declaration = _TestScenarioDeclaration(scenario_type="test")
    scenario.resource_origins = {}
    scenario.begin_test_scenario(ExecutionContext(None, []))
    scenario.begin_test_case("Validate endpoint encryption")
    scenario._step_weak_ciphers_rejected()
    return scenario._case_report.steps[0]


@pytest.mark.parametrize("scenario_type,rid_version", SCENARIOS)
@pytest.mark.parametrize(
    "ciphers,should_fail",
    [
        ("DEFAULT", False),
        ("ECDHE-ECDSA-NULL-SHA:@SECLEVEL=0", True),
    ],
)
def test_weak_ciphers(tmp_path, scenario_type, rid_version, ciphers, should_fail):
    cert, key = self_signed_certificate()
    pem = tmp_path / "server.pem"
    pem.write_bytes(cert + key)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.maximum_version = ssl.TLSVersion.TLSv1_2
    ctx.set_ciphers(ciphers)
    ctx.load_cert_chain(pem)

    def serve():
        conn, _ = listener.accept()
        try:
            ctx.wrap_socket(conn, server_side=True).close()
        except OSError:
            pass

    with socket.create_server(("127.0.0.1", 0)) as listener:
        thread = Thread(target=serve, daemon=True)
        thread.start()
        step = _run_step(scenario_type, rid_version, listener.getsockname()[1])
        thread.join()

    assert len(step.failed_checks) == (1 if should_fail else 0)
    assert len(step.passed_checks) == (0 if should_fail else 1)


@pytest.mark.parametrize("scenario_type,rid_version", SCENARIOS)
def test_weak_ciphers_connection_closed(scenario_type, rid_version):
    with socket.create_server(("127.0.0.1", 0)) as listener:
        thread = Thread(target=lambda: listener.accept()[0].close(), daemon=True)
        thread.start()
        step = _run_step(scenario_type, rid_version, listener.getsockname()[1])
        thread.join()

    assert not step.failed_checks
    assert len(step.passed_checks) == 1


@pytest.mark.parametrize("scenario_type,rid_version", SCENARIOS)
def test_weak_ciphers_unreachable(scenario_type, rid_version):
    with socket.create_server(("127.0.0.1", 0)) as listener:
        port = listener.getsockname()[1]

    step = _run_step(scenario_type, rid_version, port)

    assert len(step.failed_checks) == 1
    assert step.failed_checks[0].summary == "Connection to HTTPS port failed"
