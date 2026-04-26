from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    anthropic_api_key: str = ""
    anthropic_base_url: str = ""
    anthropic_model: str = "claude-sonnet-4-6"

    db_path: str = "./data/town.db"
    log_dir: str = "./logs"

    host: str = "0.0.0.0"
    port: int = 8000

    short_memory_turns: int = 10

    gossip_tick_seconds: int = 60
    gossip_seed_count: int = 5

    price_tick_seconds: int = 5
    initial_cash: float = 100_000.0
    max_cards_per_day: int = 2

    max_leverage: float = 2.0
    maintenance_margin_ratio: float = 0.20

    # Futures
    futures_margin_rate: float = 0.12       # 保证金率 12%（杠杆约 8x）
    futures_multiplier: float = 1.0         # 简化：每张合约 = 1 份标的
    futures_contract_days: int = 30         # 合约存续天数
    futures_maintenance_ratio: float = 0.06 # 维持保证金率 6%（小于初始 12%，给波动空间）
    sim_initial_cash: float = 50_000.0      # 模拟资金 ¥5万
    sim_grad_threshold: int = 5             # 模拟单 5 笔后毕业到真仓

    # Options (MVP-5)
    options_expiry_days: int = 30           # 期权合约存续 30 天
    options_default_iv: float = 0.30        # 默认隐含波动率 30%
    options_risk_free_rate: float = 0.03    # 无风险利率 3%

    # Options seller (MVP-5b)
    options_seller_margin_ratio: float = 0.20  # 保证金率 20% × strike
    options_seller_min_floor: float = 0.10     # 最低底线 10% × strike
    options_seller_liq_ratio: float = 0.50     # 浮亏 ≥ 保证金 × 0.5 时强平

    # Strategies (MVP-6)
    strategy_tick_seconds: int = 10         # 策略评估间隔（独立于价格 tick）
    strategy_max_active: int = 3            # 同时运行的最大策略数

    # Gazette (MVP-7)
    gazette_day_seconds: int = 600          # 1 游戏日 = 10 分钟
    gazette_bribe_cash: float = 5000.0      # 现金收买价
    gazette_bribe_reputation: float = 5.0   # 信誉免费门槛
    gazette_highlight_factor: float = 1.2   # 推高乘数
    gazette_suppress_factor: float = 0.7    # 压低乘数

    # Review (MVP-8)
    review_week_days: int = 7               # 1 周 = 7 游戏日
    review_season_weeks: int = 4            # 1 季度 = 4 周

    # Reveal (MVP-9)
    suspicion_reveal_threshold: float = 70.0  # NPC 摊牌阈值

    def ensure_dirs(self) -> None:
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        Path(self.log_dir).mkdir(parents=True, exist_ok=True)


settings = Settings()
settings.ensure_dirs()
