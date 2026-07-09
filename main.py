"""三角洲行情与凑战备助手 - AstrBot 插件入口。

适配 AstrBot v4.26.x star API：
  - astrbot.api.star 的 Star / register / Context
  - @filter.command 注册指令，async generator + yield 返回
  - _conf_schema.json 注入配置（__init__ 的 config 参数）

数据源（可配置，见 _conf_schema.json）：
  - dfapi   免费物品图鉴（df-api.vercel.app，116+ 件真实物品，无实时价）
  - datadi  交易行实时价格（三角洲数据帝，需 api_token；未配置自动降级 dfapi）

指令（统一前缀 /df，支持中文/英文/拼音别名）：
  /df 价格 <商品名>      物品图鉴 + 实时价（若有）
  /df 战备 <目标战备值>   最省钱的凑战备方案（Top-K）
  /df 搜索 <关键词>       模糊搜索物品
  /df 刷新               刷新缓存（可设管理员）
  /df 帮助
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from astrbot.api import logger
from astrbot.api.event import filter, AstrMessageEvent
from astrbot.api.star import Context, Star, register

# 兼容「作为包」与「顶层 main 模块」两种加载方式
try:
    from .core.market import MarketService
    from .core.planner import LoadoutPlanner
    from .core.providers import DFApiProvider, DataDiProvider, ProviderError
except ImportError:  # pragma: no cover
    from core.market import MarketService
    from core.planner import LoadoutPlanner
    from core.providers import DFApiProvider, DataDiProvider, ProviderError

HELP_TEXT = """📦 三角洲行情与凑战备助手
/df 价格 <商品名>    查物品图鉴/实时价
/df 战备 <目标战备>   最省钱的凑战备方案
/df 搜索 <关键词>     模糊搜索物品
/df 刷新             刷新缓存（管理员）
/df 帮助             显示本帮助

💡 当前免费源为物品图鉴；实时交易行价需配置数据帝 token。"""

_DATA_DIR = Path(__file__).parent / "data"
_DFAPI_DEFAULT = "https://df-api.vercel.app"

# 指令别名表
ALIAS_PRICE = {"价格", "price", "jg"}
ALIAS_LOADOUT = {"战备", "loadout", "zb"}
ALIAS_SEARCH = {"搜索", "search", "ss"}
ALIAS_REFRESH = {"刷新", "refresh"}
ALIAS_HELP = {"帮助", "help", "h"}


def _fmt_item(snap, currency: str = "万") -> str:
    """格式化物品快照：图鉴信息 + 实时价（有则显示）。"""
    lines = [f"📦 {snap.name}"]
    tags = []
    if snap.grade is not None:
        tags.append(f"品质{snap.grade}")
    if snap.source:
        tags.append(f"源:{snap.source}")
    if tags:
        lines.append("  " + "  ".join(tags))
    if snap.desc:
        lines.append(f"  {snap.desc[:70]}")
    if snap.has_real_price:
        lines.append(f"  💰 最新均价 {snap.price:,}{currency}")
        ex = []
        if snap.buy_price:
            ex.append(f"买入{snap.buy_price:,}")
        if snap.sell_price:
            ex.append(f"卖出{snap.sell_price:,}")
        if ex:
            lines.append("  " + "  ".join(ex))
    else:
        lines.append("  💰 暂无实时交易行价（图鉴源；配置数据帝 token 可查实时价）")
    if snap.updated_at:
        import time
        lines.append(f"  更新：{time.strftime('%m-%d %H:%M', time.localtime(snap.updated_at))}")
    return "\n".join(lines)


@register("astrbot_plugin_delta_market", "windfall", "三角洲行情查询与凑战备助手", "0.1.0")
class DeltaMarketPlugin(Star):
    def __init__(self, context: Context, config: Optional[dict] = None):
        super().__init__(context)
        self.config = config or {}
        self.market: Optional[MarketService] = None
        self.planner: Optional[LoadoutPlanner] = None
        self._topk = 3
        self._admin_qq = ""
        self._currency = "万"

    def _build_provider(self, ptype: str, base_url: str, token: str, timeout: float):
        """根据配置构造 provider；datadi 未配置则降级 dfapi。"""
        if ptype == "datadi":
            try:
                return DataDiProvider(base_url=base_url, token=token, timeout=timeout)
            except ProviderError:
                logger.warning("数据帝未配置 api_base_url/token，自动降级 dfapi 图鉴源")
                return DFApiProvider(base_url=_DFAPI_DEFAULT, timeout=timeout)
        return DFApiProvider(base_url=base_url or _DFAPI_DEFAULT, token=token, timeout=timeout)

    async def initialize(self):
        cfg = self.config
        provider = self._build_provider(
            ptype=cfg.get("provider", "dfapi"),
            base_url=cfg.get("api_base_url", _DFAPI_DEFAULT),
            token=cfg.get("api_token", ""),
            timeout=float(cfg.get("request_timeout", 10.0)),
        )
        self.market = MarketService(
            provider=provider,
            items_meta_path=str(_DATA_DIR / "items_meta.json"),
            cache_ttl=int(cfg.get("cache_ttl", 600)),
            max_search=int(cfg.get("max_search_results", 10)),
        )
        slots = json.loads((_DATA_DIR / "slots.json").read_text(encoding="utf-8"))["slots"]
        self.planner = LoadoutPlanner(slots)
        self._topk = int(cfg.get("planner_topk", 3))
        self._admin_qq = str(cfg.get("admin_qq", "") or "")
        self._currency = self.market.currency.split("（")[0] or "万"
        logger.info(
            "三角洲行情助手已就绪 | 数据源 %s(%s) | 物品 %d 件",
            provider.name, cfg.get("api_base_url"), len(self.market.items_by_name),
        )

    async def terminate(self):
        if self.market:
            await self.market.close()

    # ---------- 指令入口 ----------
    @filter.command("df")
    async def df(self, event: AstrMessageEvent):
        """三角洲助手总入口：/df <子命令> [参数]"""
        toks = event.message_str.strip().split()
        if toks and toks[0].lstrip("/").lower() == "df":
            toks = toks[1:]
        if not toks:
            yield event.plain_result(HELP_TEXT)
            return

        sub, args = toks[0], toks[1:]

        if sub in ALIAS_PRICE:
            async for msg in self._cmd_price(event, args):
                yield msg
        elif sub in ALIAS_LOADOUT:
            async for msg in self._cmd_loadout(event, args):
                yield msg
        elif sub in ALIAS_SEARCH:
            async for msg in self._cmd_search(event, args):
                yield msg
        elif sub in ALIAS_REFRESH:
            async for msg in self._cmd_refresh(event):
                yield msg
        elif sub in ALIAS_HELP:
            yield event.plain_result(HELP_TEXT)
        else:
            yield event.plain_result(HELP_TEXT)

    # ---------- 子命令 ----------
    async def _cmd_price(self, event: AstrMessageEvent, args: list[str]):
        name = " ".join(args).strip()
        if not name:
            yield event.plain_result("用法：/df 价格 <商品名>\n例：/df 价格 AKM突击步枪")
            return
        snap = await self.market.get_price(name)
        if not snap:
            yield event.plain_result(
                f"❌ 未查到「{name}」。\n可用 /df 搜索 <关键词> 查找准确名称。"
            )
            return
        yield event.plain_result(_fmt_item(snap, self._currency))

    async def _cmd_loadout(self, event: AstrMessageEvent, args: list[str]):
        if not args or not args[0].isdigit():
            yield event.plain_result("用法：/df 战备 <目标战备值>\n例：/df 战备 120000")
            return
        target = int(args[0])
        candidates = await self.market.build_candidates()
        plans = self.planner.plan(target, candidates, topk=self._topk)
        if not plans:
            yield event.plain_result(
                "❌ 凑战备失败：必选槽位（主武器/头盔/防弹衣）缺少物品数据。\n"
                "请在 data/items_meta.json 补充对应装备。"
            )
            return
        blocks = [f"🛡 凑战备方案（目标 {target:,}）共 {len(plans)} 套："]
        for i, p in enumerate(plans, 1):
            blocks.append(f"\n—— 方案 {i} ——")
            blocks.append(p.format(self._currency))
        yield event.plain_result("\n".join(blocks))

    async def _cmd_search(self, event: AstrMessageEvent, args: list[str]):
        kw = " ".join(args).strip()
        if not kw:
            yield event.plain_result("用法：/df 搜索 <关键词>")
            return
        results = await self.market.search(kw)
        if not results:
            yield event.plain_result(f"❌ 未搜到含「{kw}」的物品。")
            return
        lines = [f"🔍 搜索「{kw}」共 {len(results)} 条："]
        for p in results:
            grade = f" 品质{p.grade}" if p.grade is not None else ""
            price = f"  {p.price:,}{self._currency}" if p.has_real_price else ""
            lines.append(f"  · {p.name}{grade}{price}")
        yield event.plain_result("\n".join(lines))

    async def _cmd_refresh(self, event: AstrMessageEvent):
        if self._admin_qq:
            try:
                sender = str(event.get_sender_id())
            except Exception:
                sender = ""
            if sender != self._admin_qq:
                yield event.plain_result("⛔ 仅管理员可刷新缓存。")
                return
        n = await self.market.refresh()
        yield event.plain_result(f"✅ 已刷新缓存，目录 {n} 条。")
