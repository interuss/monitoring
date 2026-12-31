import base64
import json
import re
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime, timedelta
from itertools import combinations
from urllib.parse import urlparse

from implicitdict import ImplicitDict
from loguru import logger
from uas_standards.astm.f3548.v21.api import (
    OPERATIONS,
    ChangeConstraintReferenceResponse,
    ChangeOperationalIntentReferenceResponse,
    Constraint,
    ConstraintReference,
    ExchangeRecord,
    GetConstraintDetailsResponse,
    GetOperationalIntentDetailsResponse,
    OperationalIntent,
    OperationalIntentReference,
    OperationID,
    PutConstraintDetailsParameters,
    PutConstraintReferenceParameters,
    PutOperationalIntentDetailsParameters,
    PutOperationalIntentReferenceParameters,
    USSLogSet,
)

from monitoring.monitorlib.geotemporal import Volume4DCollection
from monitoring.monitorlib.infrastructure import get_token_claims
from monitoring.monitorlib.kml.historical import (
    HistoricalVolumesCollection,
    VolumeType,
    render_historical_volumes_collections,
)


def _decode_body(body: str | None) -> dict:
    if not body:
        return {}
    return json.loads(base64.b64decode(body))


def _manager_of(record: ExchangeRecord) -> str:
    headers = {}
    for header in record.headers or []:
        if ":" in header:
            k, v = header.split(":", 1)
            headers[k.strip()] = v.strip()
    return get_token_claims(headers).get("sub", "[Unknown manager]")


def _version_of(ref: OperationalIntentReference | ConstraintReference) -> str:
    return f"v{ref.version} ({ref.ovn})"


def _deleted(type: VolumeType, name: str, t: datetime) -> HistoricalVolumesCollection:
    return HistoricalVolumesCollection(
        type=type,
        name=name,
        version="[deleted]",
        state="Ended",
        volumes=Volume4DCollection([]),
        active_at=t,
    )


def _op_intent(
    op_intent: OperationalIntent, t: datetime
) -> HistoricalVolumesCollection:
    ref = op_intent.reference
    return HistoricalVolumesCollection(
        type=VolumeType.OperationalIntent,
        name=f"{ref.manager} {ref.id}",
        version=_version_of(ref),
        state=ref.state.value,
        volumes=Volume4DCollection.from_f3548v21(
            (op_intent.details.volumes or [])
            + (op_intent.details.off_nominal_volumes or [])
        ),
        active_at=t,
    )


def _constraint(constraint: Constraint, t: datetime) -> HistoricalVolumesCollection:
    ref = constraint.reference
    return HistoricalVolumesCollection(
        type=VolumeType.Constraint,
        name=f"{ref.manager} {ref.id}",
        version=_version_of(ref),
        state="",
        volumes=Volume4DCollection.from_f3548v21(constraint.details.volumes),
        active_at=t,
    )


def _put_oir(
    record: ExchangeRecord, req: dict, resp: dict, t: datetime
) -> HistoricalVolumesCollection:
    params = ImplicitDict.parse(req, PutOperationalIntentReferenceParameters)
    ref = ImplicitDict.parse(
        resp, ChangeOperationalIntentReferenceResponse
    ).operational_intent_reference
    return HistoricalVolumesCollection(
        type=VolumeType.OperationalIntent,
        name=f"{ref.manager} {ref.id}",
        version=_version_of(ref),
        state=ref.state.value,
        volumes=Volume4DCollection.from_f3548v21(params.extents),
        active_at=t,
    )


def _delete_oir(
    record: ExchangeRecord, req: dict, resp: dict, t: datetime
) -> HistoricalVolumesCollection:
    ref = ImplicitDict.parse(
        resp, ChangeOperationalIntentReferenceResponse
    ).operational_intent_reference
    return _deleted(VolumeType.OperationalIntent, f"{ref.manager} {ref.id}", t)


def _notify_op_intent(
    record: ExchangeRecord, req: dict, resp: dict, t: datetime
) -> HistoricalVolumesCollection:
    params = ImplicitDict.parse(req, PutOperationalIntentDetailsParameters)
    if "operational_intent" in params and params.operational_intent:
        return _op_intent(params.operational_intent, t)
    return _deleted(
        VolumeType.OperationalIntent,
        f"{_manager_of(record)} {params.operational_intent_id}",
        t,
    )


def _get_op_intent(
    record: ExchangeRecord, req: dict, resp: dict, t: datetime
) -> HistoricalVolumesCollection:
    return _op_intent(
        ImplicitDict.parse(
            resp, GetOperationalIntentDetailsResponse
        ).operational_intent,
        t,
    )


def _put_cr(
    record: ExchangeRecord, req: dict, resp: dict, t: datetime
) -> HistoricalVolumesCollection:
    params = ImplicitDict.parse(req, PutConstraintReferenceParameters)
    ref = ImplicitDict.parse(
        resp, ChangeConstraintReferenceResponse
    ).constraint_reference
    return HistoricalVolumesCollection(
        type=VolumeType.Constraint,
        name=f"{ref.manager} {ref.id}",
        version=_version_of(ref),
        state="",
        volumes=Volume4DCollection.from_f3548v21(params.extents),
        active_at=t,
    )


def _delete_cr(
    record: ExchangeRecord, req: dict, resp: dict, t: datetime
) -> HistoricalVolumesCollection:
    ref = ImplicitDict.parse(
        resp, ChangeConstraintReferenceResponse
    ).constraint_reference
    return _deleted(VolumeType.Constraint, f"{ref.manager} {ref.id}", t)


def _notify_constraint(
    record: ExchangeRecord, req: dict, resp: dict, t: datetime
) -> HistoricalVolumesCollection:
    params = ImplicitDict.parse(req, PutConstraintDetailsParameters)
    if "constraint" in params and params.constraint:
        return _constraint(params.constraint, t)
    return _deleted(
        VolumeType.Constraint, f"{_manager_of(record)} {params.constraint_id}", t
    )


def _get_constraint(
    record: ExchangeRecord, req: dict, resp: dict, t: datetime
) -> HistoricalVolumesCollection:
    return _constraint(
        ImplicitDict.parse(resp, GetConstraintDetailsResponse).constraint, t
    )


_HANDLERS: dict[
    OperationID,
    Callable[
        [ExchangeRecord, dict, dict, datetime],
        HistoricalVolumesCollection,
    ],
] = {
    OperationID.CreateOperationalIntentReference: _put_oir,
    OperationID.UpdateOperationalIntentReference: _put_oir,
    OperationID.DeleteOperationalIntentReference: _delete_oir,
    OperationID.NotifyOperationalIntentDetailsChanged: _notify_op_intent,
    OperationID.GetOperationalIntentDetails: _get_op_intent,
    OperationID.CreateConstraintReference: _put_cr,
    OperationID.UpdateConstraintReference: _put_cr,
    OperationID.DeleteConstraintReference: _delete_cr,
    OperationID.NotifyConstraintDetailsChanged: _notify_constraint,
    OperationID.GetConstraintDetails: _get_constraint,
}

_PATH_PATTERNS: dict[OperationID, re.Pattern] = {
    op_id: re.compile(re.sub(r"\{[^}]+\}", "[^/]+", OPERATIONS[op_id].path) + "$")
    for op_id in _HANDLERS
}


def _operation_of(record: ExchangeRecord) -> OperationID | None:
    path = urlparse(record.url).path
    for op_id, pattern in _PATH_PATTERNS.items():
        if OPERATIONS[op_id].verb == record.method.upper() and pattern.search(path):
            return op_id
    return None


def _resolve_operational_intent_version(
    observations: list[tuple[ExchangeRecord, HistoricalVolumesCollection]],
) -> list[HistoricalVolumesCollection]:
    observations.sort(key=lambda observation: observation[1].active_at)
    earliest = observations[0][1]
    details = [
        (r, hvc) for r, hvc in observations if r.method.upper() in {"GET", "POST"}
    ]
    dss = next((hvc for r, hvc in observations if r.method.upper() == "PUT"), None)

    if not details:
        return [replace(earliest, version=f"{earliest.version} (DSS reference)")]

    # Datetime resolution is one microsecond. A difference of 1 ms is inconsistent.
    time_tolerance = timedelta(microseconds=999)
    if all(
        a.volumes == b.volumes
        or a.volumes.is_equivalent(b.volumes, time_tolerance=time_tolerance)
        for (_, a), (_, b) in combinations(details, 2)
    ):
        return [replace(details[0][1], active_at=earliest.active_at)]

    logger.warning(
        f"Inconsistent operational intent details for {earliest.name} {earliest.version}"
    )
    versions = []
    if dss is not None:
        versions.append(replace(dss, version=f"{dss.version} (DSS)"))
    for record, hvc in details:
        method = record.method.upper()
        # GET details come from the responding USS. POST details come from the sender.
        source = urlparse(record.url).netloc if method == "GET" else _manager_of(record)
        if not source or source == "[Unknown manager]":
            source = hvc.name.rsplit(" ", 1)[0]
        suffix = f"{source} {method} {hvc.active_at.isoformat()}"
        versions.append(replace(hvc, version=f"{hvc.version} ({suffix})"))
    return versions


def collect_usslogsets_historical_volumes(
    log_sets: list[USSLogSet],
) -> list[HistoricalVolumesCollection]:
    """Collect the operational intent and constraint volume history from USSLogSets."""
    records = [record for log_set in log_sets for record in log_set.messages or []]
    records.sort(key=lambda r: r.request_time.value.datetime)

    historical_volume_collections: list[HistoricalVolumesCollection] = []
    operational_intents: dict[
        tuple[str, str], list[tuple[ExchangeRecord, HistoricalVolumesCollection]]
    ] = {}
    seen: set[tuple[VolumeType, str, str]] = set()
    for record in records:
        op_id = _operation_of(record)
        if op_id is None:
            continue
        if record.get("problem") or not 200 <= (record.response_code or 0) < 300:
            continue
        t = (record.get("response_time") or record.request_time).value.datetime
        try:
            hvc = _HANDLERS[op_id](
                record,
                _decode_body(record.request_body),
                _decode_body(record.response_body),
                t,
            )
        except (ValueError, TypeError, KeyError) as e:
            logger.warning(
                f"Skipping {record.method} {record.url} at {record.request_time.value}: {e}"
            )
            continue
        if hvc.type == VolumeType.OperationalIntent and hvc.version != "[deleted]":
            operational_intents.setdefault((hvc.name, hvc.version), []).append(
                (record, hvc)
            )
            continue
        key = hvc.type, hvc.name, hvc.version
        if key in seen:
            continue
        seen.add(key)
        historical_volume_collections.append(hvc)

    for observations in operational_intents.values():
        historical_volume_collections.extend(
            _resolve_operational_intent_version(observations)
        )
    return sorted(historical_volume_collections, key=lambda hvc: hvc.active_at)


def render_usslogsets_kml(log_sets: list[USSLogSet]) -> str:
    """Render the operational intents and constraints of ASTM F3548-21 USSLogSets into a single KML."""
    return render_historical_volumes_collections(
        collect_usslogsets_historical_volumes(log_sets)
    )
