"""定义多资产投研的资产、标的和数据来源，提供只读行情与研究计算。"""

from backend.research.profiles import ASSET_PROFILES, AssetResearchProfile, get_asset_profile

__all__ = ["ASSET_PROFILES", "AssetResearchProfile", "get_asset_profile"]
