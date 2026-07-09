"""凑战备规划算法。

问题建模
--------
给定若干装备槽位，每个槽位最多选一件装备，必选槽必须选一件；
求「总战备值 ≥ 目标（或最接近目标）且总价最低」的装备组合。

解法
----
分组背包 DP。状态 = {累计战备值: (最低总价, 已选装备元组)}，
逐槽位迭代合并；对同一累计战备值只保留总价最低的分支（强剪枝）。
物品规模有限（数十件），可达战备值为离散有限集，状态量可控。

依赖
----
只依赖 models（LoadoutEntry / LoadoutPlan），不依赖任何 provider —— 低耦合，
便于脱离 AstrBot 单独单测。
"""
from __future__ import annotations

from .models import LoadoutEntry, LoadoutPlan


class LoadoutPlanner:
    def __init__(self, slots: list[dict]):
        """slots: data/slots.json 的 slots 列表（[{key,name,required,...}]）。"""
        self._slot_order = [s["key"] for s in slots]
        self._required = {s["key"] for s in slots if s.get("required")}

    def plan(
        self,
        target: int,
        candidates: list[LoadoutEntry],
        topk: int = 3,
    ) -> list[LoadoutPlan]:
        """生成至多 topk 套凑战备方案。

        candidates: 带价格的装备候选（LoadoutEntry），需已按物品填充好 slot 与 price。
        """
        # 1. 按槽位分组
        by_slot: dict[str, list[LoadoutEntry]] = {k: [] for k in self._slot_order}
        for c in candidates:
            if c.item.slot in by_slot:
                by_slot[c.item.slot].append(c)

        # 2. 必选槽若无候选，无法成方案（交由上层提示补数据）
        for r in self._required:
            if not by_slot[r]:
                return []

        # 3. 分组背包 DP
        #    state[combat] = (min_price, picks_tuple)
        state: dict[int, tuple[int, tuple]] = {0: (0, ())}
        for slot_key in self._slot_order:
            cands = by_slot[slot_key]
            must = slot_key in self._required
            # 必选槽：只能选某件；可选槽：可选某件 或 跳过(None)
            options = cands if must else (cands + [None])
            nxt: dict[int, tuple[int, tuple]] = {}
            for combat, (price, picks) in state.items():
                for c in options:
                    if c is None:
                        self._merge(nxt, combat, price, picks)
                    else:
                        self._merge(
                            nxt,
                            combat + c.combat_power,
                            price + c.price,
                            picks + (c,),
                        )
            state = nxt
            if not state:  # 不应发生（必选已有候选），防御
                return []

        # 4. 选方案
        return self._select(state, target, topk)

    @staticmethod
    def _merge(
        state: dict[int, tuple[int, tuple]],
        combat: int,
        price: int,
        picks: tuple,
    ) -> None:
        """合并到状态：同一累计战备值只保留总价最低的分支。"""
        cur = state.get(combat)
        if cur is None or price < cur[0]:
            state[combat] = (price, picks)

    @staticmethod
    def _select(
        state: dict[int, tuple[int, tuple]],
        target: int,
        topk: int,
    ) -> list[LoadoutPlan]:
        """从最终状态里挑方案：优先 总战备≥target 中总价最低；否则最接近 target。"""
        items = [(combat, price, picks) for combat, (price, picks) in state.items()]
        ge = [x for x in items if x[0] >= target]
        if ge:
            # 满足目标：总价升序，同价取战备更高
            ge.sort(key=lambda x: (x[1], -x[0]))
            ranked = ge
        else:
            # 无法达标：按与目标差值升序，再按总价
            items.sort(key=lambda x: (abs(x[0] - target), x[1]))
            ranked = items
        return [LoadoutPlan(target=target, entries=list(p)) for _, _, p in ranked[:topk]]
