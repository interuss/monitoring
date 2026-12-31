import pytest
from implicitdict import StringBasedDateTime

from monitoring.monitorlib.clients.mock_uss.interactions import (
    AuthenticatedRIDClient,
    Interaction,
    QueryDirection,
)
from monitoring.monitorlib.fetch import (
    Query,
    QueryType,
    RequestDescription,
    ResponseDescription,
)
from monitoring.uss_qualifier.resources.interuss.uss_identification import (
    AccessTokenIdentifier,
    USSIdentificationResource,
    USSIdentificationSpecification,
    USSIdentifiers,
)
from monitoring.uss_qualifier.scenarios.astm.netrid.v22a.dp_authentication import (
    _authenticated_reads,
    _identity,
)

SEARCH = QueryType.F3411v22aUSSSearchFlights
DETAILS = QueryType.F3411v22aUSSGetFlightDetails
CLIENT = AuthenticatedRIDClient(issuer="authority", subject="observer")


def _read(operation: QueryType, status: int = 200) -> Interaction:
    body = (
        {"flights": [{"id": "flight"}]}
        if operation == SEARCH
        else {"details": {"id": "flight"}}
    )
    return Interaction(
        direction=QueryDirection.Incoming,
        authenticated_rid_client=CLIENT,
        query=Query(
            request=RequestDescription(
                method="GET", url="https://example.test/uss/flights"
            ),
            response=ResponseDescription(
                code=status,
                json=body,
                elapsed_s=0.1,
                reported=StringBasedDateTime("2026-01-01T00:00:00Z"),
            ),
            query_type=operation,
        ),
    )


# This test is AI-generated and has not been closely inspected by a human.
@pytest.mark.parametrize("operation", [SEARCH, DETAILS])
def test_authentication_requires_the_right_operation_and_flight(operation: QueryType):
    good = _read(operation)
    assert _authenticated_reads([good], operation, CLIENT, "flight")
    assert not _authenticated_reads([], operation, CLIENT, "flight")
    assert not _authenticated_reads([good], operation, CLIENT, "other")
    other = SEARCH if operation == DETAILS else DETAILS
    assert not _authenticated_reads([_read(other)], operation, CLIENT, "flight")
    good.direction = QueryDirection.Outgoing
    assert not _authenticated_reads([good], operation, CLIENT, "flight")


# This test is AI-generated and has not been closely inspected by a human.
@pytest.mark.parametrize("operation", [SEARCH, DETAILS])
@pytest.mark.parametrize("status", [401, 403])
def test_a_success_does_not_hide_a_denied_read(operation: QueryType, status: int):
    assert not _authenticated_reads(
        [_read(operation), _read(operation, status)], operation, CLIENT, "flight"
    )


# This test is AI-generated and has not been closely inspected by a human.
@pytest.mark.parametrize("operation", [SEARCH, DETAILS])
@pytest.mark.parametrize("status", [404, 500])
def test_authenticated_retry_still_requires_a_success(
    operation: QueryType, status: int
):
    failed = _read(operation, status)
    assert not _authenticated_reads([failed], operation, CLIENT, "flight")
    assert _authenticated_reads([failed, _read(operation)], operation, CLIENT, "flight")
    failed.authenticated_rid_client = None
    assert not _authenticated_reads(
        [failed, _read(operation)], operation, CLIENT, "flight"
    )


# This test is AI-generated and has not been closely inspected by a human.
@pytest.mark.parametrize("operation", [SEARCH, DETAILS])
@pytest.mark.parametrize(
    "identity",
    [
        None,
        AuthenticatedRIDClient(issuer="other", subject="observer"),
        AuthenticatedRIDClient(issuer="authority", subject="another"),
    ],
)
def test_each_read_requires_receiver_verified_identity(
    operation: QueryType, identity: AuthenticatedRIDClient | None
):
    bad = _read(operation)
    bad.authenticated_rid_client = identity
    assert not _authenticated_reads(
        [bad, _read(operation)], operation, CLIENT, "flight"
    )


# This test is AI-generated and has not been closely inspected by a human.
def test_token_mapping_must_be_unambiguous_and_explicit():
    ids = {"dp": USSIdentifiers(access_tokens=[AccessTokenIdentifier(**CLIENT)])}
    resource = USSIdentificationResource(
        USSIdentificationSpecification(uss_identifiers=ids), "test"
    )
    assert _identity(resource, "dp") == CLIENT
    with pytest.raises(ValueError, match="Missing observer"):
        _identity(resource, "unknown")
    resource.identifiers["another"] = USSIdentifiers(
        access_tokens=[AccessTokenIdentifier(issuer="authority")]
    )
    with pytest.raises(ValueError, match="Ambiguous"):
        _identity(resource, "dp")
    with pytest.raises(ValueError, match="Specify"):
        _identity(resource, "another")
