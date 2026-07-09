# 三角洲行情与凑战备助手 · astrbot_plugin_delta_market

> 一个 AstrBot 插件：查询《三角洲行动》物品信息，并按装备槽位智能规划**最省钱的凑战备方案**。

## ✨ 功能

- 📦 **物品查询** —— 查物品图鉴（名称/品质/描述），配交易行源后还能看实时价
- 🛡 **凑战备** —— 给定目标战备值，按槽位组合「总价最低且达到目标」的 Top-K 方案
- 🔍 **模糊搜索** —— 按关键词找物品
- 🔄 **缓存刷新** —— 手动刷新（可限制仅管理员）

## 📦 安装

1. 将本目录放入 AstrBot 插件目录：`<AstrBot>/data/plugins/astrbot_plugin_delta_market/`
2. 安装依赖（在 AstrBot 的 Python 环境里）：`pip install -r requirements.txt`（仅需 httpx）
3. 重启 AstrBot，或在 WebUI「插件管理」里重载。

## 🎮 指令

| 指令 | 说明 | 示例 |
|---|---|---|
| `/df 价格 <商品名>` | 查物品图鉴/实时价 | `/df 价格 M4A1突击步枪` |
| `/df 战备 <目标战备值>` | 最省钱凑战备方案 | `/df 战备 120000` |
| `/df 搜索 <关键词>` | 模糊搜索物品 | `/df 搜索 头盔` |
| `/df 刷新` | 刷新缓存（管理员） | `/df 刷新` |
| `/df 帮助` | 显示帮助 | `/df 帮助` |

子命令支持中文 / 英文 / 拼音别名：`price`·`jg`、`loadout`·`zb`、`search`·`ss`、`refresh`、`help`·`h`。

## ⚙️ 配置

在 WebUI → 插件配置里设置，或编辑 `_conf_schema.json` 的默认值：

| 配置项 | 默认值 | 说明 |
|---|---|---|
| `provider` | `dfapi` | 数据源：`dfapi`(免费图鉴) / `datadi`(交易行实时价) |
| `api_base_url` | `https://df-api.vercel.app` | 数据源地址 |
| `api_token` | `""` | 鉴权 token（datadi 必填） |
| `cache_ttl` | `600` | 缓存有效期（秒） |
| `request_timeout` | `10` | 请求超时（秒） |
| `max_search_results` | `10` | 搜索返回最大条数 |
| `planner_topk` | `3` | 凑战备返回方案数 |
| `admin_qq` | `""` | 管理员 QQ（限 `/df 刷新`），空=不鉴权 |

## 🔌 数据源（重点）

三角洲的数据源分两类，**插件默认用免费的图鉴源即可运行**：

| 类型 | 源 | 价格 | 含实时价 | 状态 |
|---|---|---|---|---|
| **物品图鉴** | [df-api.vercel.app](https://github.com/zhuba-Ahhh/df-api)（上游腾讯官方） | 免费 | ❌ | ✅ 已接入，116+ 件真实物品 |
| **交易行实时价** | 三角洲数据帝（work-api.apifox.cn） | 付费/申请 | ✅ | 骨架已留，填 token 即用 |

- **dfapi（默认）**：免费、稳定、数据来自腾讯官方图鉴接口。提供物品名称/品质/描述/图标/属性，**不含交易行实时价格**。
- **datadi**：三角洲数据帝提供取自游戏真实交易行的实时价，属**付费/申请制**。插件已内置 `DataDiProvider` 骨架，拿到 token 后在配置里填 `provider=datadi` + `api_base_url` + `api_token` 即可。
- **降级保护**：选了 `datadi` 但没填 token，插件会自动降级回 `dfapi` 图鉴源，保证始终可用。

**换/加数据源**：实现 `core/providers/base.py` 的 `MarketDataProvider` 四个方法，在 `main.py` 的 `_build_provider()` 里注册即可，不动算法与指令。

> ⚠️ 社区数据源非官方，可能限流/变更/下线。凑战备的价格取不到时，自动用本地 `items_meta.json` 的战备值兜底，仍能输出方案。

## 🏗 架构（低耦合）

```
main.py                       指令入口（AstrBot star API）+ provider factory
└─ core/
   ├─ market.py               MarketService：缓存门面
   │  └─ providers/           数据源（可插拔）
   │     ├─ base.py           MarketDataProvider 抽象基类
   │     ├─ dfapi_provider.py 图鉴源（免费，默认）
   │     └─ datadi_provider.py 交易行价格源（付费，骨架）
   ├─ planner.py              凑战备 DP 算法（只依赖 models）
   └─ models.py               Item / PriceSnapshot / LoadoutPlan
└─ data/
   ├─ items_meta.json         物品战备值元数据
   └─ slots.json              装备槽位定义
```

依赖方向单向（指令→MarketService→Provider抽象←具体实现；Planner 只依赖 models）。换源不改算法与指令。

## 🧮 凑战备算法

分组背包 DP：装备按槽位分组，必选槽必选一件、可选槽可跳过；状态 = {累计战备值 → 最低总价}，逐槽迭代合并，同战备值只留最低价分支（剪枝）。最终从「总战备 ≥ 目标」中取总价最低的 Top-K，无法达标则取最接近的。

## 🛠 扩展

- **加物品**：编辑 `data/items_meta.json`（`{id,name,slot,combat_power,rarity}`），`name` 需与数据源返回一致。
- **改槽位**：编辑 `data/slots.json`。
- **校准战备值**：`combat_power` 为估值，按游戏实际数据校准更准。

## 🧪 本地测试（脱离 AstrBot）

```bash
python demo.py     # 直接驱动 core 层，验证图鉴查询/搜索/凑战备/目录
```

## 📜 致谢与免责

- 数据源：[zhuba-Ahhh/df-api](https://github.com/zhuba-Ahhh/df-api)、三角洲行动社区
- 仅供学习交流。游戏数据版权归腾讯 /《三角洲行动》所有；不保证数据准确性与服务持续可用。
