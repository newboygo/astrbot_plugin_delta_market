"""市场数据源抽象基类。

所有数据源（df-api 社区封装 / 三角洲数据帝 / 直连腾讯 / 自建爬虫）
都实现此接口。上层（MarketService / planner / 指令）只依赖本抽象，
换数据源不需要改动算法与指令逻辑。
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Optional

from ..models import PriceSnapshot


class ProviderError(Exception):
    """数据源访问错误（网络/解析/鉴权等）。"""


class MarketDataProvider(ABC):
    name: str = "base"

    @abstractmethod
    async def get_price(self, item_name: str) -> Optional[PriceSnapshot]:
        """查询单个物品的实时价格。无结果返回 None。"""

    @abstractmethod
    async def search(self, keyword: str, limit: int = 10) -> list[PriceSnapshot]:
        """按关键词模糊搜索物品价格。"""

    @abstractmethod
    async def fetch_catalog(self) -> list[PriceSnapshot]:
        """拉取全量价格目录，供凑战备批量取价。"""

    async def aclose(self) -> None:
        """释放资源（如 http client）。默认无操作。"""
        return None
