from datetime import datetime
from enum import StrEnum

from implicitdict import ImplicitDict

from monitoring.monitorlib.fetch import Query


class QueryDirection(StrEnum):
    Incoming = "Incoming"
    """The query originated from a remote client and was handled by the system reporting the interaction."""

    Outgoing = "Outgoing"
    """The system reporting the interaction initiated the query to a remote server."""


class AuthenticatedRIDClient(ImplicitDict):
    """Identity verified by the receiving mock RID service provider."""

    issuer: str
    subject: str


class Interaction(ImplicitDict):
    query: Query
    direction: QueryDirection
    authenticated_rid_client: AuthenticatedRIDClient | None = None
    """Only reported for incoming RID requests with a verified, expiring bearer token."""

    def interaction_time(self) -> datetime:
        """
        Returns the time the interaction occurred: this returns min(received_at, initiated_at)
        or whichever of the two is defined.

        Raises ValueError if neither received_at nor initiated_at is defined.
        """
        if "received_at" in self.query.request and "initiated_at" in self.query.request:
            return min(
                self.query.request.received_at.datetime,
                self.query.request.initiated_at.datetime,
            )
        elif "received_at" in self.query.request:
            return self.query.request.received_at.datetime
        elif "initiated_at" in self.query.request:
            return self.query.request.initiated_at.datetime
        else:
            raise ValueError(
                f"There is no received_at or initiated_at field in the interaction {self}"
            )


class ListLogsResponse(ImplicitDict):
    interactions: list[Interaction]
