from monitoring.uss_qualifier.resources.interuss.shared_asset_coordination import (
    AssetClaim,
    DSSAvailabilityState,
    Exclusive,
    Shared,
    SharedAssetIdentifier,
    SharedAssetType,
)

EXCLUSIVE_DSS_AVAILABILITY = AssetClaim(
    SharedAssetIdentifier(asset_type=SharedAssetType.DSSAvailability),
    Exclusive(),
)
DSS_AVAILABILITY_FOR_PLANNING = AssetClaim(
    SharedAssetIdentifier(asset_type=SharedAssetType.DSSAvailability),
    Shared(DSSAvailabilityState.AvailableForPlanning),
)
