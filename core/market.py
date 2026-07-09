"""MarketService：缓存 + 取价门面。

职责
----
- 包装 provider，叠加 TTL 缓存，避免高频请求
- 把本地 items_meta（静态战备值）与 provider 实时价格匹配，
  为 LoadoutPlanner 生成带价候选
- 对外暴露指令层使用的统一 API（get_price / search / refresh / build_candidates）

低耦合：指令层与 planner 都只依赖本服务，不直接触碰 provider。
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Optional

from .models import Item, PriceSnapshot, LoadoutEntry
from .providers import MarketDataProvider, ProviderError


class MarketService:
    def __init__(
        self,
        provider: MarketDataProvider,
        items_meta_path: str,
        cache_ttl: int = 600,
        max_search: int = 10,
    ):
        self.provider = provider
        self.cache_ttl = cache_ttl
        self.max_search = max_search
        self._cache: dict[str, tuple[float, PriceSnapshot]] = {}

        meta = json.loads(Path(items_meta_path).read_text(encoding="utf-8"))
        self.currency = meta.get("currency", "万")
        self.items_by_name: dict[str, Item] = {}
        for d in meta.get("items", []):
            it = Item(
                id=d["id"],
                name=d["name"],
                slot=d["slot"],
                combat_power=int(d.get("combat_power", 0)),
                rarity=int(d.get("rarity", 0)),
            )
            self.items_by_name[it.name] = it

    # ---------- 价格查询（带缓存） ----------
    async def get_price(self, name: str) -> Optional[PriceSnapshot]:
        cached = self._cache.get(name)
        if cached and (time.time() - cached[0]) < self.cache_ttl:
            return cached[1]
        try:
            snap = await self.provider.get_price(name)
        except ProviderError:
            snap = None
        if snap:
            self._cache[name] = (time.time(), snap)
        return snap

    async def search(self, keyword: str) -> list[PriceSnapshot]:
        try:
            return await self.provider.search(keyword, self.max_search)
        except ProviderError:
            return []

    async def refresh(self) -> int:
        """清缓存并预热全量目录，返回拉到的条数。"""
        self._cache.clear()
        try:
            catalog = await self.provider.fetch_catalog()
        except ProviderError:
            catalog = []
        now = time.time()
        for p in catalog:
            self._cache[p.name] = (now, p)
        return len(catalog)

    # ---------- 为 planner 生成候选 ----------
    async def build_candidates(self) -> list[LoadoutEntry]:
        """本地 items_meta × 实时价格 → 带价候选。

        取不到实时价时，用物品战备值估值兜底（凑战备仍可给出方案）。
        """
        out: list[LoadoutEntry] = []
        for name, item in self.items_by_name.items():
            snap = await self.get_price(name)
            price = snap.display_price if snap and snap.display_price else item.combat_power
            out.append(LoadoutEntry(item=item, price=price))
        return out

    async def close(self) -> None:
        await self.provider.aclose()
