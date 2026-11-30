from __future__ import annotations

import time
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from enum import StrEnum
from math import isfinite
from threading import Lock
from time import monotonic
from typing import TYPE_CHECKING

from implicitdict import ImplicitDict
from loguru import logger

from monitoring.uss_qualifier.resources.resource import Resource

if TYPE_CHECKING:
    from monitoring.uss_qualifier.scenarios.scenario import GenericTestScenario


class SharedAssetType(StrEnum):
    DSSAvailability = "astm.f3548.v21.dss.uss_availability"
    """Use of USS availability states in the DSS pool."""

    MockUSSNotifications = "interuss.monitoring.mock_uss.notifications"
    """Exclusive use of mock_uss notifications and observed interactions."""


class SharedAssetState(StrEnum):
    """State in which an asset may be used by multiple consumers at once."""


class DSSAvailabilityState(SharedAssetState):
    AvailableForPlanning = "available_for_planning"


class SharedAssetIdentifier(str):
    """Identifier of a particular shared asset."""

    type: SharedAssetType
    """Type of shared asset."""

    instance: str | None = None
    """Identifier of specific instance of the shared asset type."""

    def __new__(
        cls,
        value: str | None = None,
        asset_type: SharedAssetType | None = None,
        instance: str | None = None,
    ):
        """Create a new SharedAssetIdentifier.

        Args:
            value: Full SharedAssetIdentifier representation: <type>[:<instance>]
        """
        if value:
            if asset_type or instance:
                raise ValueError(
                    "SharedAssetIdentifier may not be constructed with both a value and components"
                )
            parts = value.split(":")
            if len(parts) > 2:
                raise ValueError(
                    "Invalid SharedAssetIdentifier format; must be <type>[:<instance>]"
                )
            elif len(parts) == 2:
                asset_type = SharedAssetType(parts[0])
                instance = parts[1]
            else:
                asset_type = SharedAssetType(value)
        if asset_type is None:
            raise ValueError(
                "asset_type must be specified for SharedAssetIdentifier when value is not specified"
            )
        s = str(asset_type)
        if instance is not None:
            s += f":{instance}"
        str_value = str.__new__(cls, s)
        str_value.type = asset_type
        str_value.instance = instance
        return str_value


@dataclass(frozen=True)
class Exclusive:
    """Use of an asset that cannot overlap any other use."""


@dataclass(frozen=True)
class Shared:
    """Use compatible with other shared uses requiring the same state.

    The state is a compatibility label, not a request to establish or verify
    external state.
    """

    state: SharedAssetState


@dataclass(frozen=True)
class AssetClaim:
    asset_id: SharedAssetIdentifier
    usage: Exclusive | Shared = Exclusive()

    def is_compatible_with(self, other: AssetClaim) -> bool:
        return self.asset_id != other.asset_id or (
            isinstance(self.usage, Shared)
            and isinstance(other.usage, Shared)
            and self.usage.state == other.usage.state
        )


class SharedAssetAcquisitionError(Exception):
    """Ownership of the desired asset could not be acquired."""

    def __init__(self, msg):
        super().__init__(msg)


class SharedAssetLease(ABC):
    @abstractmethod
    def release(self) -> None:
        """Release asset explicitly (otherwise, the asset is released automatically at the end of
        scenario execution).

        The corresponding automatic release on the scenario's ExitStack becomes a no-op.
        """
        raise NotImplementedError()


class SharedAssetCoordinatorResource(Resource, ABC):
    """Resource that coordinates shared and exclusive claims on assets used by
    multiple test scenarios or other clients.

    Implementations may coordinate locally, through a remote service, or by some other means.
    Ownership is non-reentrant.  Acquisition automatically registers release with the scenario's
    ExitStack when that stack exits.

    Concrete coordinators should also inherit Resource[TheirSpecification] to declare their
    specification independently of this interface.
    """

    @abstractmethod
    def acquire(
        self, asset_id: SharedAssetIdentifier, scenario: GenericTestScenario
    ) -> SharedAssetLease:
        """Acquire exclusive use of the asset and register its release on the scenario's ExitStack.

        To avoid deadlocks, acquire multiple assets in a consistent order across callers.

        Raises: SharedAssetAcquisitionError
        """
        raise NotImplementedError()

    def acquire_claim(
        self, claim: AssetClaim, scenario: GenericTestScenario
    ) -> SharedAssetLease:
        """Acquire a claim and register its release on the scenario's ExitStack.

        The default implementation uses exclusive access for every claim.
        """
        return self.acquire(claim.asset_id, scenario)

    def acquire_claims(
        self, claims: Iterable[AssetClaim], scenario: GenericTestScenario
    ) -> tuple[SharedAssetLease, ...]:
        """Acquire all claims in asset ID order before returning their leases.

        Release is registered on the scenario's ExitStack as each lease is acquired.
        The stack also releases any earlier leases if a later acquisition fails.
        """
        ordered_claims = sorted(claims, key=lambda claim: claim.asset_id)
        return tuple(self.acquire_claim(claim, scenario) for claim in ordered_claims)


class TestRunSharedAssetCoordinatorSpecification(ImplicitDict):
    retry_interval_seconds: float
    """Delay between acquisition attempts; must be positive and finite."""

    max_wait_time_seconds: float
    """Maximum acquisition wait; zero permits only an immediate attempt."""


@dataclass(eq=False)
class _TestRunSharedAssetLease(SharedAssetLease):
    owner: GenericTestScenario
    claim: AssetClaim
    release_action: Callable[[_TestRunSharedAssetLease], None]

    def release(self) -> None:
        self.release_action(self)


class TestRunSharedAssetCoordinatorResource(
    SharedAssetCoordinatorResource,
    Resource[TestRunSharedAssetCoordinatorSpecification],
):
    """Coordinate threads sharing this instance within one test run/process.

    Provide a common instance to all participating scenarios. Separate coordinator
    instances or processes coordinate independently. Claims on different asset
    identifiers can be held concurrently.
    """

    _retry_interval_seconds: float
    _max_wait_time_seconds: float
    _state_lock: Lock
    _leases: dict[SharedAssetIdentifier, list[_TestRunSharedAssetLease]]

    def __init__(
        self,
        specification: TestRunSharedAssetCoordinatorSpecification,
        resource_origin: str,
    ):
        super().__init__(specification, resource_origin)
        if (
            not isfinite(specification.retry_interval_seconds)
            or specification.retry_interval_seconds <= 0
        ):
            raise ValueError("retry_interval_seconds must be positive and finite")
        if (
            not isfinite(specification.max_wait_time_seconds)
            or specification.max_wait_time_seconds < 0
        ):
            raise ValueError("max_wait_time_seconds must be nonnegative and finite")
        self._retry_interval_seconds = specification.retry_interval_seconds
        self._max_wait_time_seconds = specification.max_wait_time_seconds
        self._state_lock = Lock()
        self._leases = {}

    def acquire(
        self,
        asset_id: SharedAssetIdentifier,
        scenario: GenericTestScenario,
    ) -> SharedAssetLease:
        return self.acquire_claim(AssetClaim(asset_id), scenario)

    def acquire_claim(
        self, claim: AssetClaim, scenario: GenericTestScenario
    ) -> SharedAssetLease:
        asset_id = claim.asset_id
        scenario_stack = scenario.scenario_stack
        if scenario_stack is None:
            raise TypeError(
                "Acquisition requires an ExitStack established for scenario"
            )

        lease = _TestRunSharedAssetLease(
            owner=scenario,
            claim=claim,
            release_action=self._release_if_current,
        )
        deadline = monotonic() + self._max_wait_time_seconds
        current_owner = self._try_acquire(lease)
        while current_owner:
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise SharedAssetAcquisitionError(
                    f"Unable to acquire shared resource {asset_id} from {current_owner.current_state_name()} after maximum wait time of {self._max_wait_time_seconds:g} seconds (requested by {scenario.current_state_name()})"
                )

            logger.debug(
                f"Required shared resource {asset_id} is being used by {current_owner.current_state_name()}; waiting for its release (requested by {scenario.current_state_name()})"
            )
            # Do not use scenario.sleep because claims are acquired before the scenario starts
            time.sleep(min(self._retry_interval_seconds, remaining))
            current_owner = self._try_acquire(lease)

        try:
            scenario_stack.callback(lease.release)
        except BaseException:
            lease.release()
            raise

        return lease

    def _try_acquire(
        self, lease: _TestRunSharedAssetLease
    ) -> GenericTestScenario | None:
        """Return a blocking owner, or register the lease and return None."""
        asset_id = lease.claim.asset_id
        with self._state_lock:
            for current in self._leases.get(asset_id, []):
                if current.owner is lease.owner or not lease.claim.is_compatible_with(
                    current.claim
                ):
                    return current.owner
            self._leases.setdefault(asset_id, []).append(lease)
            return None

    def _release_if_current(self, lease: _TestRunSharedAssetLease) -> None:
        with self._state_lock:
            leases = self._leases.get(lease.claim.asset_id)
            if leases and lease in leases:
                leases.remove(lease)
                if not leases:
                    del self._leases[lease.claim.asset_id]
