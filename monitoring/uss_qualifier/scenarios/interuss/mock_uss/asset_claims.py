from monitoring.uss_qualifier.resources.interuss.shared_asset_coordination import (
    AssetClaim,
    Exclusive,
    SharedAssetIdentifier,
    SharedAssetType,
)

EXCLUSIVE_MOCK_USS_NOTIFICATIONS = AssetClaim(
    SharedAssetIdentifier(asset_type=SharedAssetType.MockUSSNotifications),
    Exclusive(),
)
