"""
핵심 비중 리밸런스 실행 진입점

예시:
  python run_core_rebalance.py --demo
  python run_core_rebalance.py
  python run_core_rebalance.py --json out/core_rebalance.json
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import Optional

# Windows cp949 콘솔에서도 리포트 출력이 깨지지 않도록 UTF-8 고정
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

from config import Config
from core_rebalancer import CoreRebalancer, RebalancePlan, demo_holdings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="CORE_WEIGHTS 기반 리밸런스 제안")
    parser.add_argument(
        "--demo",
        action="store_true",
        help="API 없이 샘플 보유로 계산",
    )
    parser.add_argument(
        "--json",
        type=str,
        default="",
        help="계획 JSON 저장 경로",
    )
    parser.add_argument(
        "--cash",
        type=float,
        default=None,
        help="가용 현금(USD). 미지정 시 포트폴리오/데모 기본값 사용",
    )
    return parser.parse_args()


def run_demo(cash: float) -> RebalancePlan:
    rb = CoreRebalancer(Config)
    plan = rb.build_plan(demo_holdings(), total_equity=10000.0, cash=cash)
    print(rb.format_report(plan))
    return plan


def run_live(cash: Optional[float]) -> RebalancePlan:
    """
    실잔고 연동.
    과제용 패키지에는 portfolio_manager가 없으므로,
    동일 디렉터리에 모듈이 있을 때만 호출하고 없으면 안내합니다.
    """
    try:
        from portfolio_manager import calculate_portfolio  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "실잔고 연동용 portfolio_manager 모듈이 없습니다. "
            "과제 검증은 --demo 로 실행하세요."
        ) from exc

    portfolio = calculate_portfolio()
    rb = CoreRebalancer(Config)
    plan = rb.build_plan_from_portfolio(portfolio, cash=cash or 0.0)
    print(rb.format_report(plan))

    if Config.CORE_REBALANCE_MODE == "execute" and Config.CORE_REBALANCE_ENABLED:
        result = rb.execute_plan(plan)
        print(f"\n실행 결과: {result['message']}")

    return plan


def main() -> int:
    args = parse_args()

    print("\n" + "=" * 60)
    print("CORE WEIGHTS / REBALANCER")
    print("=" * 60)
    weights = ", ".join(f"{k}={v * 100:.0f}%" for k, v in Config.CORE_WEIGHTS.items())
    print(f"목표비중: {weights}")
    print(
        f"밴드: ±{Config.CORE_REBALANCE_BAND * 100:.0f}%p | "
        f"mode={Config.CORE_REBALANCE_MODE}"
    )
    print("=" * 60 + "\n")

    errors = Config.validate()
    if errors:
        print("[WARN] 설정 오류:")
        for error in errors:
            print(f"   - {error}")
        return 1

    try:
        if args.demo:
            cash = 2100.0 if args.cash is None else args.cash
            plan = run_demo(cash)
        else:
            plan = run_live(args.cash)
    except Exception as exc:
        logger.error("리밸런스 실행 실패: %s", exc, exc_info=True)
        print(f"\n[FAIL] {exc}")
        print("힌트: API 없이 검증하려면 python run_core_rebalance.py --demo")
        return 1

    if args.json:
        out = Path(args.json)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            json.dumps(plan.to_dict(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        print(f"\n[SAVE] JSON 저장: {out}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
