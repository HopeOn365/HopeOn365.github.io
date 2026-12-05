"""
핵심 ETF(SPY/QQQ/SGOV) 목표 비중 리밸런서

역할:
- 현재 보유 비중 vs CORE_WEIGHTS 괴리 계산
- 허용 밴드(CORE_REBALANCE_BAND) 이탈 시 매수/매도 제안
- 기본 모드는 propose(제안만). execute는 향후 주문 연동용 훅

사용:
    python run_core_rebalance.py
    python run_core_rebalance.py --demo
"""

from __future__ import annotations

import json
import logging
import math
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

from config import Config

logger = logging.getLogger(__name__)


@dataclass
class HoldingSnapshot:
    ticker: str
    quantity: int
    current_price: float
    eval_amount: float


@dataclass
class RebalanceAction:
    ticker: str
    side: str  # BUY | SELL | HOLD
    target_weight: float
    current_weight: float
    drift: float
    target_value: float
    current_value: float
    delta_value: float
    suggested_qty: int
    price: float
    reason: str


@dataclass
class RebalancePlan:
    timestamp: str
    total_equity: float
    cash: float
    core_weights: Dict[str, float]
    band: float
    mode: str
    needs_rebalance: bool
    actions: List[RebalanceAction] = field(default_factory=list)
    satellite_value: float = 0.0
    satellite_weight: float = 0.0
    satellite_over_limit: bool = False
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class CoreRebalancer:
    """핵심 비중 리밸런서"""

    def __init__(self, config: Optional[type] = None):
        self.config = config or Config
        self.core_weights = {
            k.upper(): float(v) for k, v in (self.config.CORE_WEIGHTS or {}).items()
        }
        self.band = float(self.config.CORE_REBALANCE_BAND)
        self.satellite_max = float(self.config.SATELLITE_MAX_RATIO)
        self.min_trade_usd = float(self.config.CORE_REBALANCE_MIN_TRADE_USD)
        self.mode = str(self.config.CORE_REBALANCE_MODE).lower()

    def build_plan_from_portfolio(
        self, portfolio: Dict[str, Any], cash: float = 0.0
    ) -> RebalancePlan:
        """portfolio_manager.calculate_portfolio() 결과로부터 계획 생성"""
        holdings_raw = portfolio.get("overseasHoldings") or []
        summary = (portfolio.get("portfolio") or {}).get("summary") or {}
        total_eval = float(summary.get("totalEvaluation") or 0.0)

        snapshots: List[HoldingSnapshot] = []
        for h in holdings_raw:
            ticker = str(h.get("code") or "").upper()
            if not ticker:
                continue
            qty = int(h.get("quantity") or 0)
            price = float(h.get("currentPrice") or 0.0)
            eval_amt = float(h.get("evalAmount") or 0.0)
            if price <= 0 and qty > 0 and eval_amt > 0:
                price = eval_amt / qty
            snapshots.append(
                HoldingSnapshot(
                    ticker=ticker,
                    quantity=max(qty, 0),
                    current_price=max(price, 0.0),
                    eval_amount=max(eval_amt, 0.0),
                )
            )

        if cash <= 0:
            cash = float(summary.get("availableCash") or summary.get("cash") or 0.0)

        total_equity = total_eval + max(cash, 0.0)
        return self.build_plan(snapshots, total_equity=total_equity, cash=max(cash, 0.0))

    def build_plan(
        self,
        holdings: List[HoldingSnapshot],
        total_equity: Optional[float] = None,
        cash: float = 0.0,
    ) -> RebalancePlan:
        """보유 스냅샷 기준 리밸런스 계획 생성"""
        by_ticker = {h.ticker.upper(): h for h in holdings}
        holdings_value = sum(h.eval_amount for h in holdings)
        cash = max(float(cash or 0.0), 0.0)

        if total_equity is None or total_equity <= 0:
            total_equity = holdings_value + cash
        total_equity = float(total_equity)

        notes: List[str] = []
        if total_equity <= 0:
            notes.append("총 자산이 0 이하입니다. 비중 계산을 건너뜁니다.")
            return RebalancePlan(
                timestamp=datetime.now().isoformat(timespec="seconds"),
                total_equity=0.0,
                cash=cash,
                core_weights=dict(self.core_weights),
                band=self.band,
                mode=self.mode,
                needs_rebalance=False,
                notes=notes,
            )

        satellite_value = sum(
            h.eval_amount for h in holdings if h.ticker.upper() not in self.core_weights
        )
        satellite_weight = satellite_value / total_equity
        satellite_over = satellite_weight > self.satellite_max + 1e-12
        if satellite_over:
            notes.append(
                f"위성 비중 {satellite_weight * 100:.1f}%가 상한 "
                f"{self.satellite_max * 100:.0f}%를 초과합니다."
            )

        actions: List[RebalanceAction] = []
        needs = False

        for ticker, target_w in self.core_weights.items():
            holding = by_ticker.get(ticker)
            price = (
                float(holding.current_price)
                if holding and holding.current_price > 0
                else 0.0
            )
            current_value = float(holding.eval_amount) if holding else 0.0
            current_w = current_value / total_equity
            drift = current_w - target_w
            target_value = total_equity * target_w
            delta_value = target_value - current_value

            side = "HOLD"
            reason = "허용 밴드 내"
            suggested_qty = 0

            if abs(drift) > self.band + 1e-12:
                if delta_value > 0:
                    side = "BUY"
                    reason = f"목표 대비 부족 ({drift * 100:+.1f}%p)"
                else:
                    side = "SELL"
                    reason = f"목표 대비 과다 ({drift * 100:+.1f}%p)"

                if price > 0:
                    suggested_qty = int(math.floor(abs(delta_value) / price))
                else:
                    suggested_qty = 0
                    notes.append(f"{ticker}: 현재가 없어 수량 산정 불가")

                trade_notional = suggested_qty * price if price > 0 else 0.0
                if suggested_qty <= 0 or trade_notional < self.min_trade_usd:
                    side = "HOLD"
                    reason = (
                        f"밴드 이탈이나 최소주문(${self.min_trade_usd:.0f}) 미달 "
                        f"(추정 ${trade_notional:.2f})"
                    )
                    suggested_qty = 0
                elif side == "SELL" and holding:
                    suggested_qty = min(suggested_qty, holding.quantity)
                    if suggested_qty <= 0:
                        side = "HOLD"
                        reason = "매도 가능 수량 없음"

            if side in ("BUY", "SELL"):
                needs = True

            actions.append(
                RebalanceAction(
                    ticker=ticker,
                    side=side,
                    target_weight=target_w,
                    current_weight=current_w,
                    drift=drift,
                    target_value=target_value,
                    current_value=current_value,
                    delta_value=delta_value,
                    suggested_qty=suggested_qty,
                    price=price,
                    reason=reason,
                )
            )

        cash_w = cash / total_equity if total_equity > 0 else 0.0
        min_cash = float(getattr(self.config, "MIN_CASH_RATIO", 0.0) or 0.0)
        if cash_w + 1e-12 < min_cash:
            notes.append(
                f"현금 비중 {cash_w * 100:.1f}%가 최소 현금 "
                f"{min_cash * 100:.0f}%보다 낮습니다."
            )

        if not getattr(self.config, "CORE_REBALANCE_ENABLED", True):
            notes.append("CORE_REBALANCE_ENABLED=false → 제안만 보관, 실행 비활성")
            needs = False

        if self.mode == "execute":
            notes.append(
                "execute 모드는 주문 연동 전 단계입니다. 현재는 제안만 생성합니다."
            )

        return RebalancePlan(
            timestamp=datetime.now().isoformat(timespec="seconds"),
            total_equity=total_equity,
            cash=cash,
            core_weights=dict(self.core_weights),
            band=self.band,
            mode=self.mode,
            needs_rebalance=needs,
            actions=actions,
            satellite_value=satellite_value,
            satellite_weight=satellite_weight,
            satellite_over_limit=satellite_over,
            notes=notes,
        )

    def format_report(self, plan: RebalancePlan) -> str:
        """콘솔/텔레그램용 리포트"""
        lines = [
            "📊 핵심 비중 리밸런스 리포트",
            f"⏰ {plan.timestamp}",
            f"💰 총자산: ${plan.total_equity:,.2f} | 현금: ${plan.cash:,.2f}",
            f"🎯 허용괴리: ±{plan.band * 100:.0f}%p | mode={plan.mode}",
            "━━━━━━━━━━━━━━━━━━━━",
        ]

        for a in plan.actions:
            icon = {"BUY": "🟢", "SELL": "🔴", "HOLD": "⚪"}.get(a.side, "⚪")
            lines.append(
                f"{icon} {a.ticker}: 현재 {a.current_weight * 100:.1f}% → "
                f"목표 {a.target_weight * 100:.0f}% "
                f"(괴리 {a.drift * 100:+.1f}%p)"
            )
            lines.append(
                f"   평가 ${a.current_value:,.2f} / 목표 ${a.target_value:,.2f} "
                f"| Δ ${a.delta_value:+,.2f}"
            )
            if a.side in ("BUY", "SELL") and a.suggested_qty > 0:
                lines.append(
                    f"   제안: {a.side} {a.suggested_qty}주 @ ${a.price:.2f} "
                    f"(≈ ${a.suggested_qty * a.price:,.2f}) — {a.reason}"
                )
            else:
                lines.append(f"   상태: {a.side} — {a.reason}")
            lines.append("")

        lines.append(
            f"🛰️ 위성: ${plan.satellite_value:,.2f} "
            f"({plan.satellite_weight * 100:.1f}%) "
            f"/ 상한 {self.satellite_max * 100:.0f}%"
            + (" ⚠️초과" if plan.satellite_over_limit else "")
        )
        lines.append(
            "✅ 리밸런스 필요"
            if plan.needs_rebalance
            else "⏸️ 리밸런스 불필요(밴드 내)"
        )

        if plan.notes:
            lines.append("━━━━━━━━━━━━━━━━━━━━")
            for note in plan.notes:
                lines.append(f"• {note}")

        return "\n".join(lines)

    def execute_plan(self, plan: RebalancePlan) -> Dict[str, Any]:
        """
        주문 실행 훅 (현재는 미연동).
        향후 KIS 주문 API와 연결.
        """
        result = {
            "success": False,
            "executed": [],
            "message": (
                "execute 모드는 아직 주문 API와 연결되지 않았습니다. "
                "propose 결과만 사용하세요."
            ),
            "plan": plan.to_dict(),
        }
        logger.warning(result["message"])
        return result


def demo_holdings() -> List[HoldingSnapshot]:
    """로컬 검증용 샘플 보유 (총평가 ≈ $10,000)"""
    return [
        HoldingSnapshot("SPY", 6, 600.0, 3600.0),  # 36% → 목표 30% (+6%p)
        HoldingSnapshot("QQQ", 5, 500.0, 2500.0),  # 25%
        HoldingSnapshot("SGOV", 8, 100.0, 800.0),  # 8%  → 목표 20% (-12%p)
        HoldingSnapshot("XLF", 20, 50.0, 1000.0),  # 위성 10%
    ]


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    rb = CoreRebalancer()
    plan = rb.build_plan(demo_holdings(), total_equity=10000.0, cash=2100.0)
    print(rb.format_report(plan))
    print("\nJSON:")
    print(json.dumps(plan.to_dict(), indent=2, ensure_ascii=False))
