"""
Trading OS — Trade Chart Builder (Этап 4)
Строит интерактивный свечной график с наложением "коробочки" сделки:
  • Зелёная / красная коробочка от entry до exit
  • Горизонтальные линии SL и TP
  • Вертикальные маркеры входа и выхода
  • Метки цен на оси Y
"""

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from datetime import datetime, timedelta
from typing import Optional, Dict, Any
import math


# ── Цветовая схема ────────────────────────────────────────────────────────────
COLORS = {
    "bg":           "rgba(0,0,0,0)",
    "surface":      "#151820",
    "border":       "#1f2433",
    "text":         "#e2e8f0",
    "muted":        "#64748b",
    "bull_body":    "#00e5a0",   # зелёная свеча (тело)
    "bull_wick":    "#00e5a0",
    "bear_body":    "#ff4d6d",   # красная свеча
    "bear_wick":    "#ff4d6d",
    "entry_line":   "#ffd166",   # жёлтый — линия входа
    "sl_line":      "#ff4d6d",   # красный — SL
    "tp_line":      "#00e5a0",   # зелёный — TP
    "exit_line":    "#a78bfa",   # фиолетовый — выход
    "box_win":      "rgba(0,229,160,0.10)",   # фон коробочки прибыль
    "box_loss":     "rgba(255,77,109,0.10)",  # фон коробочки убыток
    "volume_bull":  "rgba(0,229,160,0.3)",
    "volume_bear":  "rgba(255,77,109,0.3)",
}


def build_trade_chart(
    df: pd.DataFrame,
    trade: Dict[str, Any],
    source: str = "yfinance",
    show_volume: bool = True,
) -> go.Figure:
    """
    Строит полный свечной график сделки.

    Args:
        df:     DataFrame со свечами (time, open, high, low, close, volume)
        trade:  Словарь сделки из trade.to_dict()
        source: Источник данных (для подписи)
        show_volume: Показывать ли объём

    Returns:
        Plotly Figure
    """
    if df.empty:
        return _empty_chart("Нет данных для отображения")

    entry_price = trade.get("entry_price")
    exit_price  = trade.get("exit_price")
    sl_price    = trade.get("sl_price")
    tp_price    = trade.get("tp_price")
    open_time   = _parse_time(trade.get("open_time"))
    close_time  = _parse_time(trade.get("close_time"))
    direction   = trade.get("direction", "buy")
    symbol      = trade.get("symbol", "")
    net_pnl     = trade.get("net_pnl")
    trade_id    = trade.get("id")

    is_winner   = (net_pnl or 0) >= 0
    is_buy      = direction == "buy"

    # ── Subplots ──────────────────────────────────────────────────────────────
    rows = 2 if show_volume else 1
    row_heights = [0.78, 0.22] if show_volume else [1.0]

    fig = make_subplots(
        rows=rows, cols=1,
        shared_xaxes=True,
        vertical_spacing=0.02,
        row_heights=row_heights,
    )

    # ── Свечи ─────────────────────────────────────────────────────────────────
    bull_mask = df["close"] >= df["open"]
    bear_mask = ~bull_mask

    # Бычьи свечи
    fig.add_trace(go.Candlestick(
        x=df["time"],
        open=df["open"], high=df["high"],
        low=df["low"],  close=df["close"],
        increasing=dict(
            line=dict(color=COLORS["bull_wick"], width=1),
            fillcolor=COLORS["bull_body"],
        ),
        decreasing=dict(
            line=dict(color=COLORS["bear_wick"], width=1),
            fillcolor=COLORS["bear_body"],
        ),
        name="Цена",
        showlegend=False,
        hovertext=[
            f"O: {row.open:.5f}  H: {row.high:.5f}<br>L: {row.low:.5f}  C: {row.close:.5f}"
            for _, row in df.iterrows()
        ],
        hoverinfo="text+x",
    ), row=1, col=1)

    # ── Volume ────────────────────────────────────────────────────────────────
    if show_volume and "volume" in df.columns:
        vol_colors = [
            COLORS["volume_bull"] if c >= o else COLORS["volume_bear"]
            for c, o in zip(df["close"], df["open"])
        ]
        fig.add_trace(go.Bar(
            x=df["time"], y=df["volume"],
            marker_color=vol_colors,
            name="Объём",
            showlegend=False,
            hovertemplate="%{y:,.0f}<extra>Объём</extra>",
        ), row=2, col=1)

    # ── Горизонтальные уровни ─────────────────────────────────────────────────
    x_start = df["time"].iloc[0]
    x_end   = df["time"].iloc[-1]

    def add_hline(price, color, label, dash="solid", width=1.5):
        if price is None:
            return
        fig.add_shape(
            type="line",
            x0=x_start, x1=x_end,
            y0=price, y1=price,
            line=dict(color=color, width=width, dash=dash),
            row=1, col=1,
        )
        # Метка справа на оси Y
        fig.add_annotation(
            x=x_end, y=price,
            text=f"  {label}: {price:.5f}",
            showarrow=False,
            xanchor="left",
            font=dict(size=9.5, color=color, family="IBM Plex Mono"),
            row=1, col=1,
        )

    add_hline(entry_price, COLORS["entry_line"],  "ENTRY", dash="solid",  width=1.5)
    add_hline(sl_price,    COLORS["sl_line"],     "SL",    dash="dash",   width=1.2)
    add_hline(tp_price,    COLORS["tp_line"],     "TP",    dash="dash",   width=1.2)
    if exit_price and exit_price != entry_price:
        add_hline(exit_price, COLORS["exit_line"], "EXIT", dash="dot", width=1.5)

    # ── Коробочка сделки (trade box) ─────────────────────────────────────────
    if open_time and close_time and entry_price and exit_price:
        box_color = COLORS["box_win"] if is_winner else COLORS["box_loss"]
        border_color = COLORS["bull_body"] if is_winner else COLORS["bear_body"]

        fig.add_shape(
            type="rect",
            x0=open_time, x1=close_time,
            y0=min(entry_price, exit_price),
            y1=max(entry_price, exit_price),
            fillcolor=box_color,
            line=dict(color=border_color, width=1.5),
            row=1, col=1,
        )

    # ── Маркеры входа и выхода ────────────────────────────────────────────────
    if open_time:
        # Найти свечу у входа
        entry_idx = _find_nearest_candle(df, open_time)
        if entry_idx is not None:
            entry_bar = df.iloc[entry_idx]
            arrow_y  = entry_bar["low"] * 0.9995 if is_buy else entry_bar["high"] * 1.0005
            arrow_ay = 30 if is_buy else -30
            arrow_sym = "▲" if is_buy else "▼"

            fig.add_annotation(
                x=entry_bar["time"],
                y=arrow_y,
                text=f"{arrow_sym} ENTRY",
                showarrow=True,
                arrowhead=2,
                arrowcolor=COLORS["entry_line"],
                arrowwidth=2,
                ax=0, ay=arrow_ay,
                font=dict(size=9, color=COLORS["entry_line"], family="IBM Plex Mono"),
                row=1, col=1,
            )

    if close_time and exit_price:
        exit_idx = _find_nearest_candle(df, close_time)
        if exit_idx is not None:
            exit_bar = df.iloc[exit_idx]
            exit_arrow_y   = exit_bar["high"] * 1.0005 if is_buy else exit_bar["low"] * 0.9995
            exit_arrow_ay  = -30 if is_buy else 30
            pnl_str = f"{net_pnl:+.2f}$" if net_pnl is not None else "EXIT"
            pnl_color = COLORS["tp_line"] if is_winner else COLORS["sl_line"]

            fig.add_annotation(
                x=exit_bar["time"],
                y=exit_arrow_y,
                text=f"✕ {pnl_str}",
                showarrow=True,
                arrowhead=2,
                arrowcolor=pnl_color,
                arrowwidth=2,
                ax=0, ay=exit_arrow_ay,
                font=dict(size=9, color=pnl_color, family="IBM Plex Mono"),
                row=1, col=1,
            )

    # ── Вертикальные линии входа/выхода ──────────────────────────────────────
    if open_time:
        fig.add_vline(
            x=open_time, line=dict(color=COLORS["entry_line"], width=1, dash="dot"),
            row=1, col=1,
        )
    if close_time:
        fig.add_vline(
            x=close_time, line=dict(color=COLORS["exit_line"], width=1, dash="dot"),
            row=1, col=1,
        )

    # ── Layout ────────────────────────────────────────────────────────────────
    pnl_str     = f"{net_pnl:+.2f}$" if net_pnl is not None else ""
    rr_str      = f"  R:R {trade.get('risk_reward') or trade.get('planned_rr') or '—'}"
    pips_str    = f"  {trade.get('pips', '')} pips" if trade.get("pips") else ""
    source_tag  = f"  ·  {source}"
    title_text  = (
        f"#{trade_id}  {symbol}  {direction.upper()}"
        f"  {'▲' if is_buy else '▼'}"
        f"  {pnl_str}{rr_str}{pips_str}{source_tag}"
    )

    fig.update_layout(
        title=dict(
            text=title_text,
            font=dict(size=12, color=COLORS["text"], family="IBM Plex Mono"),
        ),
        paper_bgcolor=COLORS["bg"],
        plot_bgcolor=COLORS["surface"],
        font=dict(family="IBM Plex Mono", color=COLORS["text"], size=10),
        margin=dict(l=8, r=120, t=44, b=8),
        hovermode="x unified",
        dragmode="pan",
        xaxis_rangeslider_visible=False,
    )

    # Оси свечей
    fig.update_xaxes(
        gridcolor=COLORS["border"], linecolor=COLORS["border"],
        tickfont_color=COLORS["muted"], showgrid=True,
        row=1, col=1,
    )
    fig.update_yaxes(
        gridcolor=COLORS["border"], linecolor=COLORS["border"],
        tickfont_color=COLORS["muted"], showgrid=True,
        tickformat=".5f",
        row=1, col=1,
    )
    if show_volume:
        fig.update_xaxes(gridcolor=COLORS["border"], row=2, col=1)
        fig.update_yaxes(
            gridcolor=COLORS["border"], showticklabels=False, row=2, col=1
        )

    return fig


def build_multi_chart(
    df: pd.DataFrame,
    trades: list,
    source: str = "yfinance",
) -> go.Figure:
    """
    График с несколькими сделками на одном символе.
    Показывает все коробочки и маркеры.
    """
    if df.empty:
        return _empty_chart("Нет данных для отображения")

    fig = make_subplots(
        rows=2, cols=1, shared_xaxes=True,
        vertical_spacing=0.02, row_heights=[0.78, 0.22],
    )

    # Свечи
    fig.add_trace(go.Candlestick(
        x=df["time"],
        open=df["open"], high=df["high"],
        low=df["low"],  close=df["close"],
        increasing=dict(line=dict(color=COLORS["bull_wick"]), fillcolor=COLORS["bull_body"]),
        decreasing=dict(line=dict(color=COLORS["bear_wick"]), fillcolor=COLORS["bear_body"]),
        name="Цена", showlegend=False,
    ), row=1, col=1)

    # Volume
    vol_colors = [
        COLORS["volume_bull"] if c >= o else COLORS["volume_bear"]
        for c, o in zip(df["close"], df["open"])
    ]
    fig.add_trace(go.Bar(
        x=df["time"], y=df["volume"],
        marker_color=vol_colors, name="Объём", showlegend=False,
    ), row=2, col=1)

    # Все коробочки
    for trade in trades:
        entry_price = trade.get("entry_price")
        exit_price  = trade.get("exit_price")
        open_time   = _parse_time(trade.get("open_time"))
        close_time  = _parse_time(trade.get("close_time"))
        net_pnl     = trade.get("net_pnl")
        is_winner   = (net_pnl or 0) >= 0
        is_buy      = trade.get("direction") == "buy"

        if not (entry_price and exit_price and open_time and close_time):
            continue

        box_color    = COLORS["box_win"] if is_winner else COLORS["box_loss"]
        border_color = COLORS["bull_body"] if is_winner else COLORS["bear_body"]

        fig.add_shape(
            type="rect",
            x0=open_time, x1=close_time,
            y0=min(entry_price, exit_price),
            y1=max(entry_price, exit_price),
            fillcolor=box_color,
            line=dict(color=border_color, width=1),
            row=1, col=1,
        )

        pnl_str = f"{net_pnl:+.2f}$" if net_pnl is not None else ""
        fig.add_annotation(
            x=close_time, y=exit_price,
            text=pnl_str,
            showarrow=False,
            font=dict(size=8, color=border_color, family="IBM Plex Mono"),
            row=1, col=1,
        )

    fig.update_layout(
        paper_bgcolor=COLORS["bg"],
        plot_bgcolor=COLORS["surface"],
        font=dict(family="IBM Plex Mono", color=COLORS["text"], size=10),
        margin=dict(l=8, r=80, t=36, b=8),
        hovermode="x unified",
        xaxis_rangeslider_visible=False,
    )
    fig.update_xaxes(gridcolor=COLORS["border"], linecolor=COLORS["border"],
                     tickfont_color=COLORS["muted"])
    fig.update_yaxes(gridcolor=COLORS["border"], linecolor=COLORS["border"],
                     tickfont_color=COLORS["muted"], tickformat=".5f")

    return fig


# ── Вспомогательные функции ───────────────────────────────────────────────────

def _empty_chart(message: str) -> go.Figure:
    fig = go.Figure()
    fig.add_annotation(
        text=message, xref="paper", yref="paper",
        x=0.5, y=0.5, showarrow=False,
        font=dict(size=16, color="#64748b", family="IBM Plex Mono"),
    )
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="#151820",
        xaxis=dict(visible=False), yaxis=dict(visible=False),
        height=400,
    )
    return fig


def _parse_time(val) -> Optional[datetime]:
    if val is None:
        return None
    if isinstance(val, datetime):
        return val
    try:
        return pd.to_datetime(val).to_pydatetime()
    except Exception:
        return None


def _find_nearest_candle(df: pd.DataFrame, target_time: datetime) -> Optional[int]:
    """Найти индекс свечи, ближайшей к target_time."""
    if df.empty or target_time is None:
        return None
    times = pd.to_datetime(df["time"])
    diffs = (times - pd.Timestamp(target_time)).abs()
    idx = diffs.argmin()
    return int(idx)
