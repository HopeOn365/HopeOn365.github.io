# 미국 ETF 투자 리밸런서 (CORE Weights Rebalancer)

개인 포트폴리오 과제용 — **핵심 ETF 목표 비중 리밸런서 1차 구현**입니다.  
현재는 **제안(propose) 전용**이며, 주문 실행은 연동하지 않습니다.

## 목표 비중

| 구분 | 티커 | 목표 |
|------|------|------|
| Core | SPY | 30% |
| Core | QQQ | 25% |
| Core | SGOV | 20% |
| Core 합계 | | **75%** |
| Satellite 상한 | | **25%** |
| 허용 괴리 | | **±5%p** |
| 모드 | | `propose` |

## 파일

| 파일 | 내용 |
|------|------|
| `config.py` | `CORE_WEIGHTS`, 밴드, 위성 상한, 모드 + 검증/출력 |
| `core_rebalancer.py` | 비중·괴리 계산, BUY/SELL 제안, 리포트 |
| `run_core_rebalance.py` | 실행 진입점 (`--demo` / 실잔고) |
| `.env` / `.env.example` | 기본값 블록 |

## 실행

```bash
cd core-rebalancer
pip install -r requirements.txt
python run_core_rebalance.py --demo
```

JSON 저장:

```bash
python run_core_rebalance.py --demo --json out/core_rebalance.json
```

설정 검증만:

```bash
python config.py
```

## 데모 기대 결과

샘플 보유(총자산 $10,000, 현금 $2,100):

- SPY 36% → 목표 30% (**+6%p 과다**) → **SELL** 제안
- QQQ 25% → 목표 25% → HOLD
- SGOV 8% → 목표 20% (**-12%p 부족**) → **BUY** 제안

## 다음 단계 (원하시면)

1. KIS 주문 API에 `execute` 모드 연결  
2. 스케줄러/텔레그램에 리밸런스 리포트 자동 발송  
3. Risk-Off 시 SGOV 목표 비중 자동 상향
