"""数据源 provider。

抽象基类 MarketDataProvider 定义统一接口；
planner 与指令层只依赖该抽象，具体实现可插拔（低耦合）。

内置实现：
  - DFApiProvider   物品图鉴源（免费，df-api.vercel.app）
  - DataDiProvider  交易行实时价格源（付费/申请，三角洲数据帝；骨架）
"""
from .base import MarketDataProvider, ProviderError
from .dfapi_provider import DFApiProvider
from .datadi_provider import DataDiProvider

__all__ = [
    "MarketDataProvider",
    "ProviderError",
    "DFApiProvider",
    "DataDiProvider",
]
