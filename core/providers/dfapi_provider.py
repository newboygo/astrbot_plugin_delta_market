"""df-api 社区数据源实现（物品图鉴）。

数据来自开源项目 zhuba-Ahhh/df-api（部署在 df-api.vercel.app），
上游为腾讯官方接口 comm.ams.game.qq.com/ide/。

⚠️ 能力说明
-----------
该源提供【物品图鉴】：名称 / 品质(grade) / 描述 / 图标 / 属性，
**不含交易行实时价格**（price 一律为 0）。
实时交易行价格需另接交易行数据源（三角洲数据帝等，见 README「数据源」）。

接口（GET，返回 {"code":1,"data":{...}}）：
  /arms/getArms                         枪械    → data.list
  /protect/getProtect?type=<t>          防具    → data.<t>
  /accessories/getAccessories?type=<t>  配件    → data.<t>
  /agent/getAgents                      干员    → data (list)
"""
from __future__ import annotations

import asyncio
import time
from typing import Any, Optional

import httpx

from .base import MarketDataProvider, ProviderError
from ..models import PriceSnapshot

_NAME_KEYS = ("objectName", "name", "Name")


class DFApiProvider(MarketDataProvider):
    name = "dfapi"
    # 防具 / 配件的 type 候选（实际可用者因游戏版本而异，逐个尝试，失败跳过）
    PROTECT_TYPES = ("helmet", "bodyArmor", "armor", "tacticalRig", "rig", "backpack", "headset")
    ACC_TYPES = ("accForeGrip", "accScope", "accMuzzle", "accMagazine", "accStock", "accGrip", "accLaser")

    def __init__(self, base_url: str, token: str = "", timeout: float = 10.0, catalog_ttl: int = 300):
        headers = {
            "User-Agent": "astrbot-delta-market/0.1",
            "Accept": "application/json",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"), timeout=timeout, headers=headers
        )
        self._catalog: list[PriceSnapshot] = []
        self._catalog_ts = 0.0
        self._catalog_ttl = catalog_ttl

    # ---------- 对外接口 ----------
    async def get_price(self, item_name: str) -> Optional[PriceSnapshot]:
        """df-api 无交易行价：在图鉴目录里按名匹配，返回图鉴信息（price=0）。"""
        cat = await self.fetch_catalog()
        needle = item_name.strip()
        for p in cat:
            if needle == p.name or needle in p.name or p.name in needle:
                return p
        return None

    async def search(self, keyword: str, limit: int = 10) -> list[PriceSnapshot]:
        cat = await self.fetch_catalog()
        kw = keyword.strip().lower()
        if not kw:
            return cat[:limit]
        return [p for p in cat if kw in p.name.lower()][:limit]

    async def fetch_catalog(self) -> list[PriceSnapshot]:
        """拉取全量图鉴目录（带 TTL 缓存，并发请求各分类）。"""
        if self._catalog and (time.time() - self._catalog_ts) < self._catalog_ttl:
            return self._catalog

        tasks = [self._safe_get("/arms/getArms")]
        tasks += [self._safe_get("/protect/getProtect", {"type": t}) for t in self.PROTECT_TYPES]
        tasks += [self._safe_get("/accessories/getAccessories", {"type": t}) for t in self.ACC_TYPES]
        results = await asyncio.gather(*tasks)

        out: list[PriceSnapshot] = []
        for data in results:
            out.extend(self._parse(data))
        # 去重（按名称）
        seen, dedup = set(), []
        for p in out:
            if p.name not in seen:
                seen.add(p.name)
                dedup.append(p)

        self._catalog = dedup
        self._catalog_ts = time.time()
        return dedup

    async def aclose(self) -> None:
        await self._client.aclose()

    # ---------- 内部 ----------
    async def _safe_get(self, path: str, params: Optional[dict] = None) -> Any:
        try:
            return await self._get_json(path, params)
        except ProviderError:
            return None

    async def _get_json(self, path: str, params: Optional[dict] = None) -> Any:
        try:
            r = await self._client.get(path, params=params)
            r.raise_for_status()
            return r.json()
        except httpx.HTTPError as e:
            raise ProviderError(f"{path}: {e}") from e

    def _parse(self, data: Any) -> list[PriceSnapshot]:
        """从 {code,data:{...}} 里抽取物品图鉴列表。"""
        res: list[PriceSnapshot] = []
        if not isinstance(data, dict):
            return res
        payload = data.get("data")
        items = None
        if isinstance(payload, dict):
            items = payload.get("list")
            if not isinstance(items, list):
                items = None
            if items is None:
                # data.<type> 形态：取第一个 list 字段
                for v in payload.values():
                    if isinstance(v, list) and v:
                        items = v
                        break
        elif isinstance(payload, list):
            items = payload

        ts = self._catalog_ts or time.time()
        for it in items or []:
            if not isinstance(it, dict):
                continue
            name = self._pick(it, _NAME_KEYS)
            if not name:
                continue
            res.append(PriceSnapshot(
                name=str(name),
                price=0,  # 图鉴源无交易行价
                grade=self._to_int(it.get("grade")),
                desc=it.get("desc"),
                pic=it.get("pic"),
                updated_at=ts,
                source=self.name,
            ))
        return res

    @staticmethod
    def _pick(d: dict, keys) -> Any:
        for k in keys:
            if d.get(k) not in (None, ""):
                return d[k]
        return None

    @staticmethod
    def _to_int(v: Any) -> Optional[int]:
        try:
            return int(v)
        except (TypeError, ValueError):
            return None
