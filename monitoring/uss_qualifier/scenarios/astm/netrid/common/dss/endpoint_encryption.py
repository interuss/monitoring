import errno
import os
import socket
import struct
from urllib.parse import urlparse

import requests
import uas_standards.astm.f3411.v19.api as v19_api
import uas_standards.astm.f3411.v22a.api as v22a_api

from monitoring.monitorlib.rid import RIDVersion
from monitoring.uss_qualifier.resources.astm.f3411.dss import DSSInstanceResource
from monitoring.uss_qualifier.scenarios.scenario import GenericTestScenario
from monitoring.uss_qualifier.suites.suite import ExecutionContext


class EndpointEncryption(GenericTestScenario):
    """
    Ensures that the endpoints of a DSS are not accessible unencrypted:
     - HTTP access should be impossible or redirect to HTTPS
     - HTTPS access should be possible
     - TLS cipher suites with an encryption strength below 128 bits should be rejected
    """

    def __init__(
        self,
        dss: DSSInstanceResource,
    ):
        super().__init__()
        self._dss = dss.dss_instance

        if self._dss.rid_version == RIDVersion.f3411_19:
            op = v19_api.OPERATIONS[v19_api.OperationID.GetIdentificationServiceArea]
        elif self._dss.rid_version == RIDVersion.f3411_22a:
            op = v22a_api.OPERATIONS[v22a_api.OperationID.GetIdentificationServiceArea]
        else:
            raise NotImplementedError(
                f"Scenario does not support RID version {self._dss.rid_version}"
            )

        non_existing_id = "00000000-0000-0000-0000-000000000000"
        http_base_url = urlparse(self._dss.base_url)._replace(scheme="http")
        self._http_get_url = f"{http_base_url.geturl()}{op.path}".replace(
            "{id}", non_existing_id
        )
        self._https_get_url = f"{self._dss.base_url}{op.path}".replace(
            "{id}", non_existing_id
        )

    def run(self, context: ExecutionContext):
        self.begin_test_scenario(context)

        if not self._dss.base_url.startswith("https://"):
            self.record_note(
                "encrypted_endpoints",
                "Cannot check encryption requirement when DSS endpoint is specified with an http:// base URL",
            )
            self.end_test_scenario()
            return

        self.begin_test_case("Validate endpoint encryption")
        self._step_http_unavailable_or_redirect()
        self._step_https_works()
        self._step_weak_ciphers_rejected()
        self.end_test_case()

        self.end_test_scenario()

    def _step_http_unavailable_or_redirect(self):
        self.begin_test_step("Attempt GET on a known valid path via HTTP")

        with self.check(
            "HTTP GET fails or redirects to HTTPS",
            self._dss.participant_id,
        ) as check:
            try:
                response = requests.get(
                    self._http_get_url,
                    timeout=10,
                )
                if not response.url.startswith("https://"):
                    # response.url contains the url of the final request after all redirects have been followed, if any
                    check.record_failed(
                        "HTTP GET request did not redirect to HTTPS",
                        details=f"Made an http GET request and obtained status code {response.status_code} with response {str(response.content)} that was not redirected to https",
                    )
            except requests.exceptions.ConnectionError:
                pass
            except requests.exceptions.Timeout:
                pass
            except OSError as e:
                if e.errno not in [
                    errno.ECONNREFUSED,
                    errno.ETIMEDOUT,
                    errno.ECONNRESET,
                    errno.ECONNABORTED,
                    errno.ECANCELED,
                ]:
                    check.record_failed(
                        "Connection to HTTP port failed for an unexpected reason",
                        details=f"Encountered socket error: {e}, while the expectation is to either run into a straight up connection refusal or a timeout.",
                    )

        self.end_test_step()

    def _step_https_works(self):
        self.begin_test_step("Attempt GET on a known valid path via HTTPS")

        with self.check(
            "HTTPS GET succeeds",
            self._dss.participant_id,
        ) as check:
            try:
                response = requests.get(
                    self._https_get_url,
                    timeout=10,
                )
                if not response.url.startswith("https://"):
                    # response.url contains the url of the final request after all redirects have been followed, if any
                    check.record_failed(
                        "HTTPS GET request redirected to HTTP",
                        details=f"Made an https GET request and obtained status code {response.status_code} with response {str(response.content)} that was redirected to http",
                    )
            except requests.RequestException as e:
                check.record_failed(
                    "Connection to HTTPS port failed",
                    details=f"Encountered exception while attempting HTTPS request: {e}",
                )

        self.end_test_step()

    def _step_weak_ciphers_rejected(self):
        self.begin_test_step("Attempt TLS handshake with weak cipher suites")

        url = urlparse(self._dss.base_url)
        assert url.hostname
        server_name = url.hostname.encode("idna")

        extensions = (
            struct.pack(
                "!HHHBH",
                0,  # Extension: server_name
                len(server_name) + 5,
                len(server_name) + 3,
                0,  # Name type: host_name
                len(server_name),
            )
            + server_name
            + bytes.fromhex(
                "000a000a0008001d001700180019"  # Extension: supported_groups
                "000b00020100"  # Extension: ec_point_formats
                "000d00140012040105010601040305030603080402010203"  # Extension: signature_algorithms
            )
        )
        body = (
            bytes.fromhex("0303")  # TLS version: 1.2
            + os.urandom(32)
            + bytes.fromhex(
                "00"  # Session ID length
                "0020"  # Cipher suites length
                "00010002003bc006c010"  # NULL
                "0003000600080014"  # Export (40 bits)
                "00090015"  # DES (56 bits)
                "000a0016c008c012"  # 3DES (112 bits)
                "00ff"  # TLS_EMPTY_RENEGOTIATION_INFO_SCSV
                "0100"  # No compression
            )
            + struct.pack("!H", len(extensions))
            + extensions
        )
        handshake = b"\x01" + len(body).to_bytes(3, "big") + body
        client_hello = b"\x16\x03\x01" + struct.pack("!H", len(handshake)) + handshake

        with self.check(
            "Cipher suites weaker than 128 bits are rejected",
            self._dss.participant_id,
        ) as check:
            try:
                with socket.create_connection(
                    (url.hostname, url.port or 443), timeout=10
                ) as sock:
                    try:
                        sock.sendall(client_hello)
                        content_type = sock.recv(1)
                    except ConnectionError, TimeoutError:
                        content_type = b""
                if content_type == b"\x16":
                    check.record_failed(
                        "TLS handshake with weak cipher suites was accepted",
                        details="The server replied with a ServerHello to a ClientHello offering only cipher suites with an encryption strength below 128 bits (NULL, export, DES and 3DES).",
                    )
            except OSError as e:
                check.record_failed(
                    "Connection to HTTPS port failed",
                    details=f"Encountered socket error while attempting TLS handshake: {e}",
                )

        self.end_test_step()
