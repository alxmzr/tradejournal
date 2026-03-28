"""
Trading OS - Parser Test Suite
Run: python test_parser.py
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from core.parser import TradeParser


def run_tests():
    parser = TradeParser()

    test_cases = [
        # ---------------------------------------------------------------
        # Format 1: Free-form (most common user input)
        # ---------------------------------------------------------------
        {
            "label": "Free-form basic",
            "input": "EURUSD buy 1.0850 SL 1.0800 TP 1.0950 lot 0.1",
            "expect": {"symbol": "EURUSD", "direction": "buy",
                       "entry_price": 1.085, "sl_price": 1.08, "tp_price": 1.095,
                       "lot_size": 0.1},
        },
        {
            "label": "Free-form SELL with tag",
            "input": "sell GBPUSD 1.2650 sl 1.2700 tp 1.2550 0.05 #Fakeout",
            "expect": {"symbol": "GBPUSD", "direction": "sell",
                       "entry_price": 1.265, "strategy_tag": "#Fakeout"},
        },
        # ---------------------------------------------------------------
        # Format 2: MT4/MT5
        # ---------------------------------------------------------------
        {
            "label": "MT4 format with datetime",
            "input": "2024.01.15 14:30 EURUSD buy 0.10 1.08500 sl: 1.0800 tp: 1.0950",
            "expect": {"symbol": "EURUSD", "direction": "buy",
                       "entry_price": 1.085, "lot_size": 0.10},
        },
        {
            "label": "MT5 ISO date",
            "input": "2024-03-20 09:15:00 XAUUSD sell 2050.50 sl:2060 tp:2020 lot:0.5",
            "expect": {"symbol": "XAUUSD", "direction": "sell",
                       "entry_price": 2050.5},
        },
        # ---------------------------------------------------------------
        # Format 3: TradingView
        # ---------------------------------------------------------------
        {
            "label": "TradingView Long",
            "input": "Long BTCUSD @ 42000 | Stop 41000 | Target 44000 | Size 0.5",
            "expect": {"symbol": "BTCUSD", "direction": "buy",
                       "entry_price": 42000.0},
        },
        # ---------------------------------------------------------------
        # Format 4: Telegram shorthand
        # ---------------------------------------------------------------
        {
            "label": "Telegram /trade command",
            "input": "/trade EURUSD B 1.0850 SL1.0800 TP1.0950 0.1",
            "expect": {"symbol": "EURUSD", "direction": "buy",
                       "entry_price": 1.085},
        },
        {
            "label": "Telegram compact slash",
            "input": "USDJPY sell 149.50/150.00/148.50 0.2",
            "expect": {"symbol": "USDJPY", "direction": "sell",
                       "entry_price": 149.5, "sl_price": 150.0, "tp_price": 148.5},
        },
        # ---------------------------------------------------------------
        # Format 5: GOLD / crypto aliases
        # ---------------------------------------------------------------
        {
            "label": "GOLD alias",
            "input": "GOLD buy 1920 SL 1900 TP 1960 0.2",
            "expect": {"symbol": "XAUUSD", "direction": "buy",
                       "entry_price": 1920.0},
        },
        {
            "label": "BTC alias",
            "input": "BTC long 42500 stop 41000 target 45000 qty 0.1",
            "expect": {"symbol": "BTCUSD", "direction": "buy"},
        },
        # ---------------------------------------------------------------
        # Derived fields
        # ---------------------------------------------------------------
        {
            "label": "R:R calculation",
            "input": "EURUSD buy 1.1000 SL 1.0950 TP 1.1150 lot 0.1",
            "expect": {"planned_rr": 3.0},  # 150 pips / 50 pips = 3:1
        },
    ]

    passed = 0
    failed = 0

    print("=" * 65)
    print("  Trading OS — Parser Test Suite")
    print("=" * 65)

    for tc in test_cases:
        result = parser.parse(tc["input"])
        errors = []

        for key, expected_val in tc["expect"].items():
            actual_val = getattr(result, key, None)
            if actual_val != expected_val:
                errors.append(f"  {key}: expected {expected_val!r}, got {actual_val!r}")

        status = "✅ PASS" if not errors else "❌ FAIL"
        print(f"\n{status}  [{tc['label']}]")
        print(f"       Input:  {tc['input'][:70]}")

        if errors:
            for e in errors:
                print(f"       {e}")
            failed += 1
        else:
            print(f"       → {result.symbol} {result.direction} @ {result.entry_price}"
                  f"  SL={result.sl_price}  TP={result.tp_price}"
                  f"  Lot={result.lot_size}  RR={result.planned_rr}"
                  f"  Session={result.trading_session}")
            passed += 1

    print("\n" + "=" * 65)
    print(f"  Results: {passed} passed, {failed} failed out of {len(test_cases)} tests")
    print("=" * 65)
    return failed == 0


if __name__ == "__main__":
    success = run_tests()
    sys.exit(0 if success else 1)
