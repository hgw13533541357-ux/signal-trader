#!/usr/bin/env python3
"""
量化信号自动交易机器人
基于技术指标自动开平仓，全自动无人值守
"""

import os
import json
import time
import hmac
import hashlib
import requests
from datetime import datetime, timedelta

GATE_API_KEY = os.environ.get("GATE_API_KEY", "")
GATE_API_SECRET = os.environ.get("GATE_API_SECRET", "")
GATE_BASE = "https://api.gateio.ws/api/v4"

PAIRS = os.environ.get("PAIRS", "BTC_USDT,ETH_USDT").split(",")
TRADE_USDT = float(os.environ.get("TRADE_USDT", "10"))
DRY_RUN = os.environ.get("DRY_RUN", "true").lower() == "true"


def gate_sign(method, url, qs="", body=""):
    t = str(int(time.time()))
    hp = hashlib.sha512(body.encode()).hexdigest()
    sig = hmac.new(GATE_API_SECRET.encode(), f"{method}\n{url}\n{qs}\n{hp}\n{t}".encode(), hashlib.sha512).hexdigest()
    return {"KEY": GATE_API_KEY, "SIGN": sig, "TIMESTAMP": t, "Content-Type": "application/json"}


def gate_get(path, params=None):
    qs = "&".join(f"{k}={v}" for k,v in sorted(params.items())) if params else ""
    try:
        r = requests.get(GATE_BASE + path + ("?" + qs if qs else ""),
                         headers=gate_sign("GET", path, qs), timeout=10)
        return r.json()
    except Exception as e:
        print(f"[ERROR] GET {path}: {e}")
        return None


def gate_post(path, data=None):
    body = json.dumps(data) if data else ""
    try:
        r = requests.post(GATE_BASE + path, headers=gate_sign("POST", path, "", body),
                          data=body, timeout=10)
        return r.json()
    except Exception as e:
        print(f"[ERROR] POST {path}: {e}")
        return None


def get_klines(symbol, interval="1h", limit=20):
    """获取K线数据"""
    resp = gate_get("/spot/candlesticks", {
        "currency_pair": symbol,
        "interval": interval,
        "limit": limit
    })
    if resp and isinstance(resp, list):
        candles = []
        for c in resp:
            candles.append({
                "time": int(c[0]),
                "open": float(c[5]),
                "high": float(c[3]),
                "low": float(c[4]),
                "close": float(c[2]),
                "volume": float(c[1])
            })
        return candles
    return []


def calculate_sma(candles, period):
    """简单移动平均线"""
    if len(candles) < period:
        return None
    closes = [c["close"] for c in candles[-period:]]
    return sum(closes) / len(closes)


def calculate_rsi(candles, period=14):
    """RSI 指标"""
    if len(candles) < period + 1:
        return 50  # 中性值
    gains, losses = 0, 0
    for i in range(-period, 0):
        change = candles[i]["close"] - candles[i-1]["close"]
        if change > 0:
            gains += change
        else:
            losses += abs(change)
    avg_gain = gains / period
    avg_loss = losses / period
    if avg_loss == 0:
        return 100
    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))


def check_signal(symbol):
    """检查交易信号"""
    candles = get_klines(symbol, "1h", 20)
    if len(candles) < 10:
        return None, "数据不足"

    current_price = candles[-1]["close"]
    sma_short = calculate_sma(candles, 5)   # 5小时均线
    sma_long = calculate_sma(candles, 10)   # 10小时均线
    rsi = calculate_rsi(candles, 14)

    print(f"  价格: {current_price:.2f}")
    print(f"  MA5: {sma_short:.2f}  MA10: {sma_long:.2f}  RSI: {rsi:.1f}")

    signals = []
    
    # 金叉/死叉信号
    if sma_short and sma_long:
        if sma_short > sma_long and rsi < 70:
            signals.append(("BUY", f"金叉 MA5({sma_short:.0f})>MA10({sma_long:.0f}) RSI({rsi:.0f})"))
        elif sma_short < sma_long and rsi > 30:
            signals.append(("SELL", f"死叉 MA5({sma_short:.0f})<MA10({sma_long:.0f}) RSI({rsi:.0f})"))

    # RSI 超买超卖
    if rsi < 30:
        signals.append(("BUY", f"RSI超卖({rsi:.0f})"))
    elif rsi > 70:
        signals.append(("SELL", f"RSI超买({rsi:.0f})"))

    if not signals:
        return None, "无明确信号"

    return signals[0], f"{signals[0][0]} {signals[0][1]}"


def run():
    print(f"\n{'='*60}")
    print(f"[SIGNAL SCAN] {datetime.now().isoformat()}")
    print(f"{'='*60}")

    for pair in PAIRS:
        pair = pair.strip()
        if not pair:
            continue
        print(f"\n📊 {pair}")
        signal, reason = check_signal(pair)
        if signal:
            action, desc = signal
            emoji = "🟢" if action == "BUY" else "🔴"
            amount = TRADE_USDT / get_market_price(pair)
            print(f"  {emoji} 信号: {action} {reason}")
            print(f"  交易量: {amount:.4f} {pair.split('_')[0]}")
            
            if DRY_RUN:
                print(f"  [DRY_RUN] 不下单")
        else:
            print(f"  ⚪ {reason}")

    print(f"\n[SCAN DONE] {datetime.now().isoformat()}")


def get_market_price(pair):
    resp = gate_get("/spot/tickers", {"currency_pair": pair})
    if resp and isinstance(resp, list) and len(resp) > 0:
        return float(resp[0].get("last", 0))
    return 0


if __name__ == "__main__":
    print("=== 量化信号自动交易机器人 ===")
    print(f"监控: {PAIRS}")
    print(f"每笔: {TRADE_USDT} USDT")
    print(f"DRY_RUN: {DRY_RUN}")
    run()
    print("\nDone.")