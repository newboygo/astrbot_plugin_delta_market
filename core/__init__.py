"""三角洲行情与凑战备助手 - 核心模块

分层：
  models      数据模型（Item / PriceSnapshot / LoadoutPlan）
  providers   数据源（抽象基类 + 具体实现），可插拔
  market      MarketService 缓存门面，供指令层调用
  planner     凑战备规划算法，只依赖 models，不依赖具体 provider
"""
