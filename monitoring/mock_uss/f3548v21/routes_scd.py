import json
import uuid

import arrow
import flask
from implicitdict import ImplicitDict, StringBasedDateTime
from loguru import logger
from uas_standards.astm.f3548.v21.api import (
    ErrorReport,
    ErrorResponse,
    GetOperationalIntentDetailsResponse,
    OperationalIntentState,
    PutOperationalIntentDetailsParameters,
)

from monitoring.mock_uss.app import webapp
from monitoring.mock_uss.auth import requires_scope
from monitoring.mock_uss.f3548v21.flight_planning import (
    conflicts_with_flightrecords,
    op_intent_from_flightrecord,
)
from monitoring.mock_uss.flights.database import FlightRecord, db
from monitoring.mock_uss.logging import query_type
from monitoring.mock_uss.user_interactions.notifications import (
    UserNotification,
    UserNotificationType,
)
from monitoring.monitorlib import scd
from monitoring.monitorlib.clients.flight_planning.planning import Conflict
from monitoring.monitorlib.fetch import QueryType


@webapp.route("/mock/scd/uss/v1/operational_intents/<entityid>", methods=["GET"])
@query_type(QueryType.F3548v21USSGetOperationalIntentDetails)
@requires_scope(scd.SCOPE_SC)
def scdsc_get_operational_intent_details(entityid: str):
    """Implements getOperationalIntentDetails in ASTM SCD API."""

    # Look up entityid in database
    tx = db.value
    flight = None
    for f in tx.flights.values():
        if f and f.op_intent and f.op_intent.reference.id == entityid:
            flight = f
            break

    # If requested operational intent doesn't exist, return 404
    if flight is None or flight.op_intent is None:
        return (
            flask.jsonify(
                ErrorResponse(
                    message=f"Operational intent {entityid} not known by this USS"
                )
            ),
            404,
        )

    # Return nominal response with details
    response = GetOperationalIntentDetailsResponse(
        operational_intent=op_intent_from_flightrecord(flight, "GET")
    )
    return flask.jsonify(response), 200


@webapp.route(
    "/mock/scd/uss/v1/operational_intents/<entityid>/telemetry", methods=["GET"]
)
@query_type(QueryType.F3548v21USSGetOperationalIntentTelemetry)
@requires_scope(scd.SCOPE_CM_SA)
def scdsc_get_operational_intent_telemetry(entityid: str):
    """Implements getOperationalIntentTelemetry in ASTM SCD API."""

    # Look up entityid in database
    tx = db.value
    flight: FlightRecord | None = None
    for f in tx.flights.values():
        if f and f.op_intent and f.op_intent.reference.id == entityid:
            flight = f
            break

    # If requested operational intent doesn't exist, return 404
    if flight is None:
        return (
            flask.jsonify(
                ErrorResponse(
                    message=f"Operational intent {entityid} not known by this USS"
                )
            ),
            404,
        )

    elif flight.op_intent and flight.op_intent.reference.state not in {
        OperationalIntentState.Contingent,
        OperationalIntentState.Nonconforming,
    }:
        return (
            flask.jsonify(
                ErrorResponse(
                    message=f"Operational intent {entityid} is not in a state that provides telemetry ({flight.op_intent.reference.state})"
                )
            ),
            409,
        )

    # TODO: implement support for telemetry
    return (
        flask.jsonify(
            ErrorResponse(
                message=f"Operational intent {entityid} has no telemetry data available."
            )
        ),
        412,
    )


@webapp.route("/mock/scd/uss/v1/operational_intents", methods=["POST"])
@query_type(QueryType.F3548v21USSNotifyOperationalIntentDetailsChanged)
@requires_scope(scd.SCOPE_SC)
def scdsc_notify_operational_intent_details_changed():
    """Implements notifyOperationalIntentDetailsChanged in ASTM SCD API."""

    # Parse the notification payload
    try:
        op_intent_data: PutOperationalIntentDetailsParameters = ImplicitDict.parse(
            flask.request.json or {}, PutOperationalIntentDetailsParameters
        )
    except ValueError as e:
        return (
            flask.jsonify(ErrorResponse(message=f"Error parsing request: {str(e)}")),
            400,
        )

    client_id = getattr(flask.request, "jwt").client_id

    for f in db.value.flights.values():
        if (
            f
            and f.op_intent
            and f.op_intent.reference.id == op_intent_data.operational_intent_id
            and f.op_intent.reference.manager != client_id
        ):
            return (
                flask.jsonify(
                    ErrorResponse(
                        message=f"Client {client_id} is not the manager of operational intent {op_intent_data.operational_intent_id}"
                    )
                ),
                403,
            )

    if op_intent_data.operational_intent:
        # An op intent is being created or modified; check if it conflicts with any flights we're managing
        with db.transact() as tx:
            if conflicts_with_flightrecords(
                op_intent_data.operational_intent, list(tx.value.flights.values())
            ):
                # Virtually notify user that another op intent conflicts with their flight
                tx.value.flight_planning_notifications.append(
                    UserNotification(
                        type=UserNotificationType.DetectedConflict,
                        observed_at=StringBasedDateTime(arrow.utcnow().datetime),
                        conflicts=Conflict.Single,  # TODO: detect multiple conflicts
                    )
                )

    # Do nothing else because this USS is unsophisticated and polls the DSS for
    # every change in its operational intents
    return "", 204


@webapp.route("/mock/scd/uss/v1/reports", methods=["POST"])
@query_type(QueryType.F3548v21USSMakeUssReport)
@requires_scope(
    [scd.SCOPE_SC, scd.SCOPE_CP, scd.SCOPE_CM, scd.SCOPE_CM_SA, scd.SCOPE_AA]
)
def scdsc_make_uss_report():
    """Implements makeUssReport in ASTM SCD API."""

    # Parse the request
    try:
        report: ErrorReport = ImplicitDict.parse(flask.request.json, ErrorReport)
    except ValueError as e:
        return (
            flask.jsonify(ErrorResponse(message=f"Error parsing request: {str(e)}")),
            400,
        )

    # Construct the ErrorReport object, primarily from the request
    if not report.report_id:
        report.report_id = str(uuid.uuid4())

    # Log the error report
    logger.info("Error report:\n" + json.dumps(report, indent=2))

    # Return the ErrorReport as the nominal response
    return flask.jsonify(report), 201
