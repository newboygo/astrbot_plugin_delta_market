"""三角洲数据帝 · 交易行实时价格源（接入骨架）。

数据帝（文档站 work-api.apifox.cn）提供取自游戏真实交易行的实时价格，
属【付费/申请制】（官方说明：成本高昂，API 收费）。

本文件为接入骨架，拿到 Token 后只需两步：
  1. 配置里填 api_token（以及文档给出的 api_base_url）
  2. 核对下方 ENDPOINT_* 常量与文档一致（不一致则按文档改）
解析层已做通用容错；若返回字段名不同，调整 _PRICE_KEYS 即可。

未配置 base_url/token 时构造即抛 ProviderError，由 main.py 的 factory
自动降级到免费的 DFApiProvider（图鉴源），保证插件始终可用。
"""
from __future__ import annotations

import time
from typing import Any, Optional

import httpx

from .base import MarketDataProvider, ProviderError
from ..models import PriceSnapshot

_PRICE_KEYS = ("price", "avgPrice", "avg_price", "均价", "最新均价", "cur_price", "last_price")
_BUY_KEYS = ("buyPrice", "buy_price", "买入价", "max_price")
_SELL_KEYS = ("sellPrice", "sell_price", "卖出价", "min_price")
_NAME_KEYS = ("name", "objectName", "itemName", "物品名")


class DataDiProvider(MarketDataProvider):
    name = "datadi"

    # ⬇️ 拿到文档后核对/修改这三个端点（默认为常见 REST 猜测值）
    ENDPOINT_PRICE = "/api/price"          # 单物品价格：?name=<物品名>
    ENDPOINT_ALL = "/api/price/all"        # 全量价格目录
    ENDPOINT_SEARCH = "/api/price/search"  # 搜索：?keyword=<词>（无则回退全量过滤）

    def __init__(self, base_url: str, token: str = "", timeout: float = 10.0):
        if not base_url or not token:
            raise ProviderError("DataDiProvider 需同时配置 api_base_url 与 api_token")
        headers = {
            "User-Agent": "astrbot-delta-market/0.1",
            "Accept": "application/json",
            "Authorization": f"Bearer {token}",  # token 传递方式，必要时按文档改
        }
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"), timeout=timeout, headers=headers
        )

    # ---------- 对外接口 ----------
    async def get_price(self, item_name: str) -> Optional[PriceSnapshot]:
        data = await self._get(self.ENDPOINT_PRICE, {"name": item_name})
        return self._extract_one(item_name, data)

    async def search(self, keyword: str, limit: int = 10) -> list[PriceSnapshot]:
        try:
            data = await self._get(self.ENDPOINT_SEARCH, {"keyword": keyword, "limit": limit})
            return [self._build(it) for it in self._iter(data)][:limit]
        except ProviderError:
            # 无独立搜索端点 → 全量目录本地过滤
            cat = await self.fetch_catalog()
            kw = keyword.strip().lower()
            return [p for p in cat if kw in p.name.lower()][:limit]

    async def fetch_catalog(self) -> list[PriceSnapshot]:
        data = await self._get(self.ENDPOINT_ALL)
        return [self._build(it) for it in self._iter(data)]

    async def aclose(self) -> None:
        await self._client.aclose()

    # ---------- 内部 ----------
    async def _get(self, path: str, params: Optional[dict] = None) -> Any:
        try:
            r = await self._client.get(path, params=params)
            r.raise_for_status()
            return r.json()
        except httpx.HTTPError as e:
            raise ProviderError(f"{path}: {e}") from e

    @staticmethod
    def _iter(data: Any) -> list:
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            for k in ("data", "list", "items", "result", "rows"):
                v = data.get(k)
                if isinstance(v, list):
                    return v
            if any(k in data for k in _PRICE_KEYS + _NAME_KEYS):
                return [data]
        return []

    def _extract_one(self, name: str, data: Any) -> Optional[PriceSnapshot]:
        needle = (name or "").strip().lower()
        for it in self._iter(data):
            nm = self._pick(it, _NAME_KEYS) or name
            if needle and needle in str(nm).lower():
                return self._build(it)
        return None

    def _build(self, it: dict) -> PriceSnapshot:
        return PriceSnapshot(
            name=str(self._pick(it, _NAME_KEYS) or "?"),
            price=self._pick_int(it, _PRICE_KEYS) or 0,
            buy_price=self._pick_int(it, _BUY_KEYS),
            sell_price=self._pick_int(it, _SELL_KEYS),
            grade=self._to_int(it.get("grade")),
            updated_at=time.time(),
            source=self.name,
        )

    @staticmethod
    def _pick(d: Any, keys) -> Any:
        if not isinstance(d, dict):
            return None
        for k in keys:
            if d.get(k) not in (None, ""):
                return d[k]
        return None

    @classmethod
    def _pick_int(cls, d: Any, keys) -> Optional[int]:
        v = cls._pick(d, keys)
        if v is None:
            return None
        try:
            return int(float(str(v).replace(",", "").strip()))
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _to_int(v: Any) -> Optional[int]:
        try:
            return int(v)
        except (TypeError, ValueError):
            return None
