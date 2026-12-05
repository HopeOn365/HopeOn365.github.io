"""
핵심 비중(CORE_WEIGHTS) 및 리밸런서 설정

개인 포트폴리오 과제용 — propose(제안) 모드 중심.
원본 트레이딩 시스템(config.py)의 CORE 설정을 분리·정리한 버전입니다.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Dict, List

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

from dotenv import load_dotenv


def _parse_core_weights(raw: str) -> Dict[str, float]:
    """CORE_WEIGHTS 문자열 파싱. 예: SPY:0.30,QQQ:0.25,SGOV:0.20"""
    weights: Dict[str, float] = {}
    for part in (raw or "").split(","):
        part = part.strip()
        if not part or ":" not in part:
            continue
        ticker, value = part.split(":", 1)
        ticker = ticker.strip().upper()
        try:
            weight = float(value.strip())
        except ValueError:
            continue
        if ticker and weight >= 0:
            weights[ticker] = weight
    return weights


BASE_DIR = Path(__file__).resolve().parent
ENV_FILE = BASE_DIR / ".env"

if ENV_FILE.exists():
    load_dotenv(ENV_FILE)
    print(f"[OK] .env 파일 로드 완료: {ENV_FILE}")
else:
    print(f"[WARN] .env 파일 없음: {ENV_FILE}")
    print("   .env.example 파일을 복사하여 .env 파일을 생성하세요")


class Config:
    """핵심 비중 / 리밸런서 환경변수"""

    # --------------------------------------------
    # 핵심 비중 (CORE) + 리밸런서
    # SPY/QQQ/SGOV는 목표 비중 유지, 나머지는 위성(satellite)
    # --------------------------------------------
    CORE_WEIGHTS: Dict[str, float] = _parse_core_weights(
        os.getenv("CORE_WEIGHTS", "SPY:0.30,QQQ:0.25,SGOV:0.20")
    )
    CORE_ETFS: List[str] = list(CORE_WEIGHTS.keys()) or ["SPY", "QQQ", "SGOV"]

    # 목표 비중 대비 허용 괴리(절대 %p). 예: 0.05 = ±5%p
    CORE_REBALANCE_BAND: float = float(os.getenv("CORE_REBALANCE_BAND", "0.05"))
    # 위성(동적 추천) 최대 비중
    SATELLITE_MAX_RATIO: float = float(os.getenv("SATELLITE_MAX_RATIO", "0.25"))
    # 리밸런스 활성화 / 모드(propose=제안만, execute=주문 실행-향후)
    CORE_REBALANCE_ENABLED: bool = (
        os.getenv("CORE_REBALANCE_ENABLED", "true").lower() == "true"
    )
    CORE_REBALANCE_MODE: str = os.getenv("CORE_REBALANCE_MODE", "propose").lower()
    # 최소 주문 금액(USD). 이하면 스킵
    CORE_REBALANCE_MIN_TRADE_USD: float = float(
        os.getenv("CORE_REBALANCE_MIN_TRADE_USD", "50.0")
    )
    SGOV_TICKER: str = os.getenv("SGOV_TICKER", "SGOV")

    # 현금 하한(리포트 참고용)
    MIN_CASH_RATIO: float = float(os.getenv("MIN_CASH_RATIO", "0.1"))

    @classmethod
    def validate(cls) -> List[str]:
        """설정 유효성 검사 (CORE 중심)"""
        errors: List[str] = []

        if not cls.CORE_WEIGHTS:
            errors.append(
                "CORE_WEIGHTS가 비어있습니다 (예: SPY:0.30,QQQ:0.25,SGOV:0.20)"
            )
        else:
            core_sum = sum(cls.CORE_WEIGHTS.values())
            if core_sum <= 0 or core_sum > 1.0 + 1e-9:
                errors.append(
                    f"CORE_WEIGHTS 합계는 0~1 사이여야 합니다 (현재 {core_sum:.4f})"
                )
            if core_sum + cls.SATELLITE_MAX_RATIO > 1.0 + 1e-9:
                errors.append(
                    f"CORE_WEIGHTS({core_sum:.2f})+SATELLITE_MAX_RATIO("
                    f"{cls.SATELLITE_MAX_RATIO:.2f})가 1을 초과합니다"
                )
            for required in ("SPY", "QQQ", cls.SGOV_TICKER.upper()):
                if required not in {k.upper() for k in cls.CORE_WEIGHTS}:
                    errors.append(f"CORE_WEIGHTS에 {required}가 없습니다")

        if not 0 < cls.CORE_REBALANCE_BAND <= 0.5:
            errors.append("CORE_REBALANCE_BAND는 0~0.5 사이여야 합니다")

        if not 0 <= cls.SATELLITE_MAX_RATIO <= 1:
            errors.append("SATELLITE_MAX_RATIO는 0~1 사이여야 합니다")

        if cls.CORE_REBALANCE_MODE not in ("propose", "execute"):
            errors.append("CORE_REBALANCE_MODE는 'propose' 또는 'execute'여야 합니다")

        if cls.CORE_REBALANCE_MIN_TRADE_USD < 0:
            errors.append("CORE_REBALANCE_MIN_TRADE_USD는 0 이상이어야 합니다")

        if not 0 <= cls.MIN_CASH_RATIO < 1:
            errors.append("MIN_CASH_RATIO는 0~1 사이여야 합니다")

        return errors

    @classmethod
    def print_config(cls) -> bool:
        """현재 CORE 설정 출력"""
        print("\n" + "=" * 60)
        print("CORE WEIGHTS / REBALANCER 설정")
        print("=" * 60)

        core_sum = sum(cls.CORE_WEIGHTS.values()) if cls.CORE_WEIGHTS else 0.0
        weights_txt = (
            ", ".join(f"{k}={v * 100:.0f}%" for k, v in cls.CORE_WEIGHTS.items())
            or "미설정"
        )
        print("\n[핵심 비중 CORE]")
        print(f"  목표비중:  {weights_txt} (합계 {core_sum * 100:.0f}%)")
        print(f"  허용괴리:  ±{cls.CORE_REBALANCE_BAND * 100:.0f}%p")
        print(f"  위성상한:  {cls.SATELLITE_MAX_RATIO * 100:.0f}%")
        print(
            f"  리밸런스:  {'ON' if cls.CORE_REBALANCE_ENABLED else 'OFF'} "
            f"/ mode={cls.CORE_REBALANCE_MODE}"
        )
        print(f"  최소주문:  ${cls.CORE_REBALANCE_MIN_TRADE_USD:,.0f}")
        print(f"  최소현금:  {cls.MIN_CASH_RATIO * 100:.0f}%")
        print("=" * 60 + "\n")

        errors = cls.validate()
        if errors:
            print("[WARN] 설정 오류:")
            for error in errors:
                print(f"   - {error}")
            print()
            return False

        print("[OK] CORE 설정이 유효합니다\n")
        return True


if __name__ == "__main__":
    Config.print_config()
