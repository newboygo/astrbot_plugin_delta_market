"""本地业务逻辑测试 —— 脱离 AstrBot，直接驱动 core 层。

跑法: python demo.py
"""
import asyncio
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from core.market import MarketService
from core.planner import LoadoutPlanner
from core.providers import DFApiProvider, ProviderError

DATA = Path(__file__).parent / "data"
BASE_URL = "https://df-api.vercel.app"


def hr(t):
    print("\n" + "=" * 60 + f"\n {t}\n" + "=" * 60)


async def main():
    slots = json.loads((DATA / "slots.json").read_text(encoding="utf-8"))["slots"]
    provider = DFApiProvider(base_url=BASE_URL, timeout=12.0)
    market = MarketService(provider, items_meta_path=str(DATA / "items_meta.json"),
                           cache_ttl=600, max_search=10)
    planner = LoadoutPlanner(slots)
    cur = market.currency.split("（")[0] or "万"
    print(f"本地物品 {len(market.items_by_name)} 件 | 货币 {cur} | 数据源 {BASE_URL}")

    hr("【测试1】查询物品: M4A1突击步枪（df-api 图鉴）")
    t0 = time.time()
    snap = await market.get_price("M4A1突击步枪")
    dt = time.time() - t0
    if snap:
        print(f"✅ 命中 ({dt:.1f}s)")
        print(f"  名称: {snap.name}  品质: {snap.grade}")
        print(f"  描述: {(snap.desc or '')[:80]}")
        print(f"  实时价: {'无（图鉴源，交易行价需数据帝 token）' if not snap.has_real_price else snap.price}")
    else:
        print(f"⚠️ 未命中 ({dt:.1f}s)")

    hr("【测试2】搜索: 头盔")
    res = await market.search("头盔")
    print(f"命中 {len(res)} 条（前 8）:")
    for p in res[:8]:
        print(f"  · {p.name}  品质{p.grade}")

    hr("【测试3】凑战备: 目标 120000")
    cands = await market.build_candidates()
    plans = planner.plan(120000, cands, topk=2)
    print(f"候选 {len(cands)} 件 → 方案 {len(plans)} 套:")
    for p in plans:
        print(); print(p.format(cur))

    hr("【测试4】fetch_catalog 规模")
    try:
        cat = await provider.fetch_catalog()
        grades = {}
        for p in cat:
            grades[p.grade] = grades.get(p.grade, 0) + 1
        print(f"图鉴目录共 {len(cat)} 件 | 品质分布: {dict(sorted(grades.items(), key=lambda x: (x[0] is None, x[0])))}")
    except ProviderError as e:
        print(f"❌ {e}")

    await market.close()
    hr("本地业务逻辑测试完成")


asyncio.run(main())
