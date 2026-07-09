"""数据模型。

设计原则：纯数据 + 派生属性，不持有任何 I/O 或外部依赖，
方便 planner / 指令层独立使用与单测。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Item:
    """物品静态元数据（来自 data/items_meta.json）。"""
    id: str
    name: str
    slot: str            # 槽位 key，对应 data/slots.json
    combat_power: int = 0   # 战备值（装备价值，凑战备用）
    rarity: int = 0         # 品质等级（游戏内）


@dataclass
class PriceSnapshot:
    """物品快照（图鉴信息 + 可选实时价格）。

    免费图鉴源（df-api）只填图鉴字段，price=0；
    交易行数据源（数据帝等）才填 price/buy/sell。
    """
    name: str
    price: int = 0                       # 最新均价（交易行源才有）
    buy_price: Optional[int] = None      # 买入/挂单价
    sell_price: Optional[int] = None     # 卖出价
    updated_at: float = 0.0              # unix 时间戳
    source: str = ""
    item_id: Optional[str] = None
    # 图鉴字段（df-api 等免费源提供）
    grade: Optional[int] = None          # 品质等级
    desc: Optional[str] = None           # 物品描述
    pic: Optional[str] = None            # 图标 url

    @property
    def has_real_price(self) -> bool:
        """是否有真实交易行价格（price>0）。"""
        return bool(self.price or self.buy_price or self.sell_price)

    @property
    def display_price(self) -> int:
        """展示/计算用价格：有真实价用真实价，否则 0（由上层兜底）。"""
        return self.price or self.buy_price or self.sell_price or 0


@dataclass
class LoadoutEntry:
    """凑战备方案中的一件装备。"""
    item: Item
    price: int = 0                       # 该件的价格（实时或兜底估值）

    @property
    def combat_power(self) -> int:
        return self.item.combat_power


@dataclass
class LoadoutPlan:
    """一套凑战备方案。"""
    target: int
    entries: list[LoadoutEntry] = field(default_factory=list)

    @property
    def total_combat(self) -> int:
        return sum(e.combat_power for e in self.entries)

    @property
    def total_price(self) -> int:
        return sum(e.price for e in self.entries)

    @property
    def gap(self) -> int:
        """实际战备 - 目标战备（正=超出，负=不足）。"""
        return self.total_combat - self.target

    @property
    def accuracy(self) -> float:
        """方案对目标的吻合度 0~1。"""
        if self.target <= 0:
            return 0.0
        return max(0.0, 1.0 - abs(self.gap) / self.target)

    def format(self, currency: str = "万") -> str:
        lines = [
            f"🎯 目标战备 {self.target:,} | 实际 {self.total_combat:,}"
            f"（差 {self.gap:+,}）| 预计花费 {self.total_price:,}{currency}"
            f" | 吻合度 {self.accuracy * 100:.0f}%"
        ]
        for e in self.entries:
            lines.append(
                f"  · [{e.item.slot}] {e.item.name}  战备 {e.combat_power:,}"
                f"  价格 {e.price:,}{currency}"
            )
        return "\n".join(lines)
