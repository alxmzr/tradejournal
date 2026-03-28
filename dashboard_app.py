"""
Trading OS — Streamlit Dashboard (Этап 3)
Запуск: streamlit run dashboard/app.py
"""

import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import streamlit as st
import pandas as pd
import plotly.graph_objects as go
import plotly.express as px
from datetime import datetime, date, timedelta
from repository import TradeRepository
from parser import TradeParser
from models import TradeStatus, Direction
from data_engine import ChartDataEngine
from chart_builder import build_trade_chart, build_multi_chart

# ── Page config ─────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Trading OS",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── Theme CSS ────────────────────────────────────────────────────────────────
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;600&family=Space+Grotesk:wght@300;400;600;700&display=swap');

:root {
    --bg:        #0d0f14;
    --surface:   #151820;
    --border:    #1f2433;
    --accent:    #00e5a0;
    --accent2:   #3d7fff;
    --red:       #ff4d6d;
    --green:     #00e5a0;
    --text:      #e2e8f0;
    --muted:     #64748b;
    --mono:      'IBM Plex Mono', monospace;
    --sans:      'Space Grotesk', sans-serif;
}

html, body, [class*="css"] { background: var(--bg); color: var(--text); font-family: var(--sans); }

/* Sidebar */
[data-testid="stSidebar"] {
    background: var(--surface) !important;
    border-right: 1px solid var(--border);
}
[data-testid="stSidebar"] * { color: var(--text) !important; }

/* Metric cards */
[data-testid="stMetric"] {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 1rem 1.2rem !important;
}
[data-testid="stMetricLabel"] { color: var(--muted) !important; font-size: 0.72rem; letter-spacing: .08em; text-transform: uppercase; }
[data-testid="stMetricValue"] { color: var(--text) !important; font-family: var(--mono); font-size: 1.6rem; }
[data-testid="stMetricDelta"] { font-family: var(--mono); font-size: 0.8rem; }

/* Tabs */
[data-testid="stTabs"] button { font-family: var(--sans); font-weight: 600; color: var(--muted); border: none; }
[data-testid="stTabs"] button[aria-selected="true"] { color: var(--accent); border-bottom: 2px solid var(--accent); }

/* DataFrames */
[data-testid="stDataFrame"] { border: 1px solid var(--border); border-radius: 8px; }

/* Text inputs */
[data-testid="stTextInput"] input, [data-testid="stTextArea"] textarea {
    background: var(--surface) !important;
    border: 1px solid var(--border) !important;
    color: var(--text) !important;
    font-family: var(--mono);
}

/* Buttons */
[data-testid="stButton"] button {
    background: var(--accent) !important;
    color: #0d0f14 !important;
    font-weight: 700;
    border: none;
    border-radius: 6px;
    font-family: var(--sans);
}
[data-testid="stButton"] button:hover { opacity: .85; }

/* Divider */
hr { border-color: var(--border) !important; }

/* Section headers */
.section-title {
    font-size: .68rem;
    font-weight: 600;
    letter-spacing: .15em;
    text-transform: uppercase;
    color: var(--muted);
    margin-bottom: .5rem;
}
.stat-badge {
    display: inline-block;
    padding: .2rem .6rem;
    border-radius: 4px;
    font-family: var(--mono);
    font-size: .8rem;
    font-weight: 600;
}
.green-badge { background: rgba(0,229,160,.12); color: var(--green); }
.red-badge   { background: rgba(255,77,109,.12); color: var(--red); }
</style>
""", unsafe_allow_html=True)

# ── DB ───────────────────────────────────────────────────────────────────────
DB_PATH = os.getenv("DB_PATH", "trading_journal.db")

@st.cache_resource
def get_repo():
    return TradeRepository(DB_PATH)

repo = get_repo()

@st.cache_resource
def get_chart_engine():
    return ChartDataEngine()

chart_engine = get_chart_engine()

# ── Helpers ──────────────────────────────────────────────────────────────────
DAYS_ORDER = ["Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday"]
DAY_RU     = {"Monday":"Пн","Tuesday":"Вт","Wednesday":"Ср",
               "Thursday":"Чт","Friday":"Пт","Saturday":"Сб","Sunday":"Вс"}

def trades_to_df(trades) -> pd.DataFrame:
    if not trades:
        return pd.DataFrame()
    return pd.DataFrame([t.to_dict() for t in trades])

def plotly_dark_layout(fig, height=320):
    fig.update_layout(
        height=height,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="IBM Plex Mono", color="#e2e8f0", size=11),
        margin=dict(l=8, r=8, t=28, b=8),
        legend=dict(bgcolor="rgba(0,0,0,0)", font_size=10),
        xaxis=dict(gridcolor="#1f2433", linecolor="#1f2433", tickfont_color="#64748b"),
        yaxis=dict(gridcolor="#1f2433", linecolor="#1f2433", tickfont_color="#64748b"),
    )
    return fig

# ────────────────────────────────────────────────────────────────────────────
# SIDEBAR
# ────────────────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("## 📈 Trading OS")
    st.markdown('<div class="section-title">Навигация</div>', unsafe_allow_html=True)

    page = st.radio(
        "", ["🏠  Дашборд", "➕  Добавить сделку", "📋  Журнал", "📊  Аналитика", "🔥  Тепловая карта", "📈  Графики сделок"],
        label_visibility="collapsed"
    )
    st.divider()

    # ── Quick add form in sidebar ──
    st.markdown('<div class="section-title">Быстрый ввод</div>', unsafe_allow_html=True)
    quick_text = st.text_input("", placeholder="EURUSD buy 1.085 SL 1.08 TP 1.095 0.1",
                               label_visibility="collapsed")
    if st.button("Добавить сделку", use_container_width=True):
        if quick_text.strip():
            result = repo.add_from_text(quick_text.strip(), source="web")
            if result["success"]:
                st.success(f"✅ #{result['trade']['id']}  {result['trade']['symbol']}  {result['trade']['direction'].upper()}")
                st.cache_data.clear()
            else:
                st.error("Не удалось распарсить: " + "; ".join(result.get("errors", [])))

    st.divider()
    st.markdown(f'<div class="section-title">База данных</div>', unsafe_allow_html=True)
    stats = repo.get_summary_stats()
    st.caption(f"Всего сделок: **{stats.get('total_trades', 0)}**")
    st.caption(f"DB: `{os.path.basename(DB_PATH)}`")

# ════════════════════════════════════════════════════════════════════════════
# PAGE: DASHBOARD
# ════════════════════════════════════════════════════════════════════════════
if "Дашборд" in page:
    st.markdown("## Дашборд")

    # ── KPI row ──────────────────────────────────────────────────────────────
    all_trades = repo.get_all(limit=2000)
    df = trades_to_df(all_trades)
    s = stats

    col1, col2, col3, col4, col5, col6 = st.columns(6)
    with col1:
        st.metric("Сделок", s.get("total_trades", 0))
    with col2:
        wr = s.get("win_rate", 0)
        st.metric("Win Rate", f"{wr}%", delta=f"{wr-50:.1f}% от 50%")
    with col3:
        pnl = s.get("total_net_pnl", 0)
        st.metric("Net P&L", f"{pnl:+.2f}$", delta_color="normal")
    with col4:
        pf = s.get("profit_factor")
        pf_str = f"{pf:.2f}" if isinstance(pf, float) else "∞"
        st.metric("Profit Factor", pf_str)
    with col5:
        st.metric("Avg Win", f"{s.get('avg_win', 0):+.2f}$")
    with col6:
        st.metric("Avg Loss", f"{s.get('avg_loss', 0):+.2f}$")

    st.markdown("")

    # ── Equity Curve + Recent trades ─────────────────────────────────────────
    col_left, col_right = st.columns([2, 1])

    with col_left:
        st.markdown('<div class="section-title">Кривая доходности</div>', unsafe_allow_html=True)
        eq = repo.get_equity_curve()
        if eq:
            eq_df = pd.DataFrame(eq)
            fig = go.Figure()
            fig.add_trace(go.Scatter(
                x=eq_df["date"], y=eq_df["cumulative"],
                mode="lines", name="Net P&L",
                line=dict(color="#00e5a0", width=2),
                fill="tozeroy",
                fillcolor="rgba(0,229,160,0.06)",
            ))
            # Drawdown marker
            max_val = eq_df["cumulative"].cummax()
            drawdown = eq_df["cumulative"] - max_val
            fig.add_trace(go.Scatter(
                x=eq_df["date"], y=drawdown,
                mode="lines", name="Просадка",
                line=dict(color="#ff4d6d", width=1, dash="dot"),
                fill="tozeroy", fillcolor="rgba(255,77,109,0.06)",
            ))
            plotly_dark_layout(fig, height=300)
            fig.update_layout(xaxis_title="", yaxis_title="USD")
            st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
        else:
            st.info("Нет закрытых сделок для equity curve.")

    with col_right:
        st.markdown('<div class="section-title">Последние сделки</div>', unsafe_allow_html=True)
        recent = repo.get_all(limit=8)
        for t in recent:
            d = t.to_dict()
            pnl_val = d.get("net_pnl")
            badge_class = "green-badge" if (pnl_val or 0) >= 0 else "red-badge"
            pnl_disp = f"{pnl_val:+.2f}$" if pnl_val is not None else "open"
            dir_emoji = "▲" if d.get("direction") == "buy" else "▼"
            st.markdown(
                f"`{d['symbol']}` {dir_emoji} "
                f'<span class="stat-badge {badge_class}">{pnl_disp}</span>',
                unsafe_allow_html=True
            )

    st.divider()

    # ── P&L by Symbol + by Day ────────────────────────────────────────────────
    col_a, col_b = st.columns(2)

    with col_a:
        st.markdown('<div class="section-title">P&L по инструментам</div>', unsafe_allow_html=True)
        sym_data = repo.get_pnl_by_symbol()
        if sym_data:
            sym_df = pd.DataFrame(sym_data).sort_values("total_pnl")
            colors = ["#ff4d6d" if v < 0 else "#00e5a0" for v in sym_df["total_pnl"]]
            fig = go.Figure(go.Bar(
                x=sym_df["total_pnl"], y=sym_df["symbol"],
                orientation="h", marker_color=colors,
                text=[f"{v:+.2f}$" for v in sym_df["total_pnl"]],
                textposition="outside",
            ))
            plotly_dark_layout(fig, height=280)
            fig.update_layout(xaxis_title="Net P&L, $", yaxis_title="")
            st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
        else:
            st.info("Нет данных.")

    with col_b:
        st.markdown('<div class="section-title">P&L по дням недели</div>', unsafe_allow_html=True)
        day_data = repo.get_pnl_by_day()
        if day_data:
            day_df = pd.DataFrame(day_data)
            day_df["day_ru"] = day_df["day"].map(lambda d: DAY_RU.get(d, d))
            day_df["order"] = day_df["day"].map(
                lambda d: DAYS_ORDER.index(d) if d in DAYS_ORDER else 99
            )
            day_df = day_df.sort_values("order")
            colors = ["#ff4d6d" if v < 0 else "#00e5a0" for v in day_df["total_pnl"]]
            fig = go.Figure(go.Bar(
                x=day_df["day_ru"], y=day_df["total_pnl"],
                marker_color=colors,
                text=[f"{v:+.2f}$" for v in day_df["total_pnl"]],
                textposition="outside",
            ))
            plotly_dark_layout(fig, height=280)
            fig.update_layout(xaxis_title="", yaxis_title="Net P&L, $")
            st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
        else:
            st.info("Нет данных.")

# ════════════════════════════════════════════════════════════════════════════
# PAGE: ADD TRADE
# ════════════════════════════════════════════════════════════════════════════
elif "Добавить" in page:
    st.markdown("## ➕ Добавить сделку")

    tab1, tab2 = st.tabs(["📝 Текстовый ввод", "📋 Форма вручную"])

    # ── Text input ────────────────────────────────────────────────────────────
    with tab1:
        st.markdown("""
**Поддерживаемые форматы:**
```
EURUSD buy 1.0850 SL 1.0800 TP 1.0950 lot 0.1 #Rebound
2024.01.15 14:30 EURUSD buy 0.10 1.08500 sl: 1.0800 tp: 1.0950
Long BTCUSD @ 42000 | Stop 41000 | Target 44000 | Size 0.5
GOLD buy 1920 SL 1900 TP 1960 0.2
USDJPY sell 149.50/150.00/148.50 0.2
```
""")
        text_in = st.text_area("Введи строку сделки:", height=80, placeholder="EURUSD buy 1.0850 SL 1.0800 TP 1.0950 lot 0.1")
        dep_in  = st.number_input("Депозит на момент входа ($)", min_value=0.0, value=0.0, step=100.0)

        if st.button("✅ Добавить", key="add_text"):
            if text_in.strip():
                result = repo.add_from_text(text_in.strip(), source="web",
                                            deposit=dep_in if dep_in > 0 else None)
                if result["success"]:
                    t = result["trade"]
                    st.success(f"✅ Сделка #{t['id']} добавлена")
                    cols = st.columns(4)
                    cols[0].metric("Инструмент", t["symbol"])
                    cols[1].metric("Направление", t["direction"].upper())
                    cols[2].metric("Вход", t["entry_price"])
                    cols[3].metric("Плановый R:R", result.get("planned_rr") or "—")
                    st.cache_data.clear()
                else:
                    st.error("Ошибка парсинга: " + "; ".join(result.get("errors", [])))

        # CSV upload
        st.divider()
        st.markdown("**Или загрузи CSV файл:**")
        st.caption("Заголовки: `symbol, direction, entry, sl, tp, lot, open_time, pnl, tag`")
        csv_file = st.file_uploader("CSV файл", type=["csv"])
        if csv_file and st.button("📥 Импортировать CSV"):
            import csv as csv_mod, io
            text = csv_file.read().decode("utf-8", errors="replace")
            reader = csv_mod.DictReader(io.StringIO(text))
            added, errs = 0, 0
            for row in reader:
                r = {k.lower().strip(): v.strip() for k, v in row.items() if v}
                sym  = r.get("symbol") or r.get("pair") or ""
                dirn = r.get("direction") or r.get("type") or ""
                entr = r.get("entry") or r.get("open") or r.get("entry_price") or ""
                sl   = r.get("sl") or ""
                tp   = r.get("tp") or ""
                lot  = r.get("lot") or r.get("size") or ""
                pnl  = r.get("pnl") or r.get("profit") or ""
                tag  = r.get("tag") or r.get("strategy") or ""
                if not (sym and dirn and entr):
                    errs += 1; continue
                parts = [sym, dirn, entr]
                if sl:  parts.append(f"sl:{sl}")
                if tp:  parts.append(f"tp:{tp}")
                if lot: parts.append(f"lot:{lot}")
                if pnl: parts.append(f"pnl:{pnl}")
                if tag: parts.append(f"#{tag}")
                res = repo.add_from_text(" ".join(parts), source="csv")
                if res["success"]: added += 1
                else: errs += 1
            st.success(f"✅ Импортировано: {added} сделок, ошибок: {errs}")
            st.cache_data.clear()

    # ── Manual form ───────────────────────────────────────────────────────────
    with tab2:
        c1, c2, c3 = st.columns(3)
        symbol_f = c1.text_input("Инструмент", placeholder="EURUSD")
        dirn_f   = c2.selectbox("Направление", ["buy", "sell"])
        lot_f    = c3.number_input("Лот", min_value=0.001, value=0.01, step=0.01, format="%.3f")

        c4, c5, c6 = st.columns(3)
        entry_f  = c4.number_input("Цена входа", min_value=0.0, value=0.0, format="%.5f")
        sl_f     = c5.number_input("Stop Loss", min_value=0.0, value=0.0, format="%.5f")
        tp_f     = c6.number_input("Take Profit", min_value=0.0, value=0.0, format="%.5f")

        c7, c8 = st.columns(2)
        open_time_f  = c7.date_input("Дата входа", value=date.today())
        open_hour_f  = c8.time_input("Время входа (UTC)")
        tag_f        = st.text_input("Тег стратегии", placeholder="#Rebound")
        comment_f    = st.text_area("Комментарий", height=60)
        dep_f        = st.number_input("Депозит ($)", min_value=0.0, value=0.0, step=100.0)

        if st.button("✅ Сохранить сделку", key="add_form"):
            if symbol_f and entry_f > 0:
                open_dt = datetime.combine(open_time_f, open_hour_f)
                parts = [symbol_f, dirn_f, str(entry_f)]
                if sl_f > 0: parts.append(f"sl:{sl_f}")
                if tp_f > 0: parts.append(f"tp:{tp_f}")
                parts.append(f"lot:{lot_f}")
                parts.append(open_dt.strftime("%Y-%m-%d %H:%M"))
                if tag_f: parts.append(tag_f)
                res = repo.add_from_text(" ".join(parts), source="web",
                                         deposit=dep_f if dep_f > 0 else None)
                if res["success"]:
                    if comment_f:
                        repo.get_all(limit=1)  # refresh
                    st.success(f"✅ Сделка #{res['trade']['id']} добавлена")
                    st.cache_data.clear()
                else:
                    st.error("Ошибка: " + str(res.get("errors")))
            else:
                st.warning("Заполни инструмент и цену входа.")

# ════════════════════════════════════════════════════════════════════════════
# PAGE: JOURNAL
# ════════════════════════════════════════════════════════════════════════════
elif "Журнал" in page:
    st.markdown("## 📋 Журнал сделок")

    # Filters
    fc1, fc2, fc3, fc4 = st.columns(4)
    all_tr = repo.get_all(limit=2000)
    df_all = trades_to_df(all_tr)

    if df_all.empty:
        st.info("Журнал пуст. Добавь первую сделку!")
    else:
        symbols = ["Все"] + sorted(df_all["symbol"].dropna().unique().tolist())
        filt_sym = fc1.selectbox("Инструмент", symbols)
        filt_dir = fc2.selectbox("Направление", ["Все", "buy", "sell"])
        filt_tag = fc3.text_input("Тег", placeholder="#Rebound")
        filt_status = fc4.selectbox("Статус", ["Все", "closed", "open"])

        df_show = df_all.copy()
        if filt_sym != "Все":
            df_show = df_show[df_show["symbol"] == filt_sym]
        if filt_dir != "Все":
            df_show = df_show[df_show["direction"] == filt_dir]
        if filt_tag:
            df_show = df_show[df_show["strategy_tag"].fillna("").str.contains(filt_tag, case=False)]
        if filt_status != "Все":
            df_show = df_show[df_show["status"] == filt_status]

        # Display columns
        show_cols = ["id","symbol","direction","entry_price","exit_price",
                     "sl_price","tp_price","lot_size","net_pnl","pips",
                     "planned_rr","trading_session","day_of_week","strategy_tag",
                     "open_time","status","source"]
        show_cols = [c for c in show_cols if c in df_show.columns]

        def color_pnl(val):
            if pd.isna(val): return ""
            return "color: #00e5a0" if val > 0 else "color: #ff4d6d" if val < 0 else ""

        st.caption(f"Показано: {len(df_show)} сделок")
        st.dataframe(
            df_show[show_cols].style.applymap(color_pnl, subset=["net_pnl"])
                              .format({"net_pnl": "{:+.2f}", "entry_price": "{:.5f}",
                                       "exit_price": "{:.5f}", "planned_rr": "{:.2f}"},
                                      na_rep="—"),
            use_container_width=True, height=480
        )

        # Close trade form
        st.divider()
        st.markdown("#### Закрыть сделку")
        cc1, cc2, cc3, cc4 = st.columns(4)
        close_id  = cc1.number_input("ID сделки", min_value=1, step=1)
        close_px  = cc2.number_input("Цена выхода", min_value=0.0, format="%.5f")
        close_com = cc3.number_input("Комиссия ($)", min_value=0.0, value=0.0)
        close_sl  = cc4.number_input("Проскальзывание ($)", min_value=0.0, value=0.0)
        if st.button("Закрыть сделку"):
            t = repo.close_trade(int(close_id), close_px,
                                 commission=close_com, slippage=close_sl)
            if t:
                d = t.to_dict()
                pnl_v = d.get("net_pnl") or 0
                st.success(f"✅ #{close_id} закрыта. Net PnL: {pnl_v:+.2f}$  Pips: {d.get('pips','—')}")
                st.cache_data.clear()
            else:
                st.error(f"Сделка #{close_id} не найдена.")

# ════════════════════════════════════════════════════════════════════════════
# PAGE: ANALYTICS
# ════════════════════════════════════════════════════════════════════════════
elif "Аналитика" in page:
    st.markdown("## 📊 Аналитика")
    s = repo.get_summary_stats()

    if s.get("total_trades", 0) == 0:
        st.info("Нет закрытых сделок для анализа.")
    else:
        # ── Stats grid ──────────────────────────────────────────────────────
        st.markdown("### Ключевые метрики")
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Win Rate",      f"{s['win_rate']}%")
        m2.metric("Profit Factor", f"{s['profit_factor']:.2f}" if isinstance(s['profit_factor'], float) else "∞")
        m3.metric("Avg R:R",       f"{s.get('avg_rr') or '—'}")
        m4.metric("Total Net P&L", f"{s['total_net_pnl']:+.2f}$")

        st.divider()

        # ── Win/Loss distribution ────────────────────────────────────────────
        col1, col2 = st.columns(2)
        with col1:
            st.markdown('<div class="section-title">Win / Loss distribution</div>', unsafe_allow_html=True)
            fig = go.Figure(go.Pie(
                labels=["Прибыльные", "Убыточные"],
                values=[s["winners"], s["losers"]],
                marker_colors=["#00e5a0", "#ff4d6d"],
                hole=0.55,
                textinfo="label+percent",
                textfont_size=11,
            ))
            plotly_dark_layout(fig, height=260)
            fig.update_layout(showlegend=False)
            st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})

        with col2:
            st.markdown('<div class="section-title">P&L по сессиям</div>', unsafe_allow_html=True)
            all_tr = repo.get_all(limit=2000)
            df = trades_to_df(all_tr)
            if not df.empty and "trading_session" in df.columns:
                sess_df = df.groupby("trading_session")["net_pnl"].sum().reset_index()
                sess_df = sess_df.dropna()
                colors  = ["#00e5a0" if v >= 0 else "#ff4d6d" for v in sess_df["net_pnl"]]
                fig = go.Figure(go.Bar(
                    x=sess_df["trading_session"], y=sess_df["net_pnl"],
                    marker_color=colors,
                    text=[f"{v:+.2f}$" for v in sess_df["net_pnl"]],
                    textposition="outside",
                ))
                plotly_dark_layout(fig, height=260)
                st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})

        # ── P&L by Hour ──────────────────────────────────────────────────────
        st.markdown('<div class="section-title">P&L по часам (UTC)</div>', unsafe_allow_html=True)
        hour_data = repo.get_pnl_by_hour()
        if hour_data:
            h_df = pd.DataFrame(hour_data)
            all_hours = pd.DataFrame({"hour": list(range(24))})
            h_df = all_hours.merge(h_df, on="hour", how="left").fillna(0)
            colors = ["#00e5a0" if v >= 0 else "#ff4d6d" for v in h_df["total_pnl"]]
            fig = go.Figure(go.Bar(
                x=h_df["hour"], y=h_df["total_pnl"],
                marker_color=colors,
            ))
            plotly_dark_layout(fig, height=220)
            fig.update_layout(
                xaxis=dict(tickmode="linear", tick0=0, dtick=1, title="Час (UTC)"),
                yaxis_title="Net P&L, $"
            )
            st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})

        # ── Strategy tags ─────────────────────────────────────────────────────
        all_tr = repo.get_all(limit=2000)
        df = trades_to_df(all_tr)
        if not df.empty and "strategy_tag" in df.columns:
            tagged = df[df["strategy_tag"].notna() & (df["strategy_tag"] != "")]
            if not tagged.empty:
                st.markdown('<div class="section-title">Стратегии</div>', unsafe_allow_html=True)
                tag_stats = tagged.groupby("strategy_tag").agg(
                    count=("id","count"),
                    total_pnl=("net_pnl","sum"),
                    win_rate=("net_pnl", lambda x: round((x > 0).sum() / len(x) * 100, 1))
                ).reset_index().sort_values("total_pnl", ascending=False)

                colors = ["#00e5a0" if v >= 0 else "#ff4d6d" for v in tag_stats["total_pnl"]]
                fig = go.Figure(go.Bar(
                    x=tag_stats["strategy_tag"], y=tag_stats["total_pnl"],
                    marker_color=colors,
                    text=[f"{v:+.2f}$ ({w}%)" for v, w in zip(tag_stats["total_pnl"], tag_stats["win_rate"])],
                    textposition="outside",
                ))
                plotly_dark_layout(fig, height=250)
                st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})

# ════════════════════════════════════════════════════════════════════════════
# PAGE: HEATMAP
# ════════════════════════════════════════════════════════════════════════════
elif "Тепловая" in page:
    st.markdown("## 🔥 Тепловая карта — День / Час")

    all_tr = repo.get_all(limit=2000)
    df = trades_to_df(all_tr)

    if df.empty or "day_of_week" not in df.columns:
        st.info("Нет данных для тепловой карты.")
    else:
        df = df[df["net_pnl"].notna()]
        if df.empty:
            st.info("Нет закрытых сделок с PnL.")
        else:
            metric_opt = st.radio(
                "Метрика:", ["Net P&L ($)", "Кол-во сделок", "Win Rate (%)"],
                horizontal=True
            )

            # Build pivot
            df["day_order"] = df["day_of_week"].map(
                lambda d: DAYS_ORDER.index(d) if d in DAYS_ORDER else 99
            )
            df["day_ru"] = df["day_of_week"].map(lambda d: DAY_RU.get(d, d))

            if metric_opt == "Net P&L ($)":
                pivot = df.pivot_table(index="day_ru", columns="hour_of_day",
                                       values="net_pnl", aggfunc="sum")
                colorscale = [[0, "#ff4d6d"], [0.5, "#151820"], [1, "#00e5a0"]]
                zmid = 0
            elif metric_opt == "Кол-во сделок":
                pivot = df.pivot_table(index="day_ru", columns="hour_of_day",
                                       values="net_pnl", aggfunc="count")
                colorscale = "Blues"
                zmid = None
            else:
                pivot = df.pivot_table(index="day_ru", columns="hour_of_day",
                                       values="net_pnl",
                                       aggfunc=lambda x: round((x > 0).sum() / len(x) * 100, 1))
                colorscale = [[0, "#ff4d6d"], [0.5, "#151820"], [1, "#00e5a0"]]
                zmid = 50

            # Reorder rows
            day_order_map = {v: i for i, v in enumerate(DAY_RU.values())}
            pivot = pivot.reindex(
                sorted(pivot.index, key=lambda d: day_order_map.get(d, 99))
            )
            # Ensure all 24 hours
            for h in range(24):
                if h not in pivot.columns:
                    pivot[h] = None
            pivot = pivot[sorted(pivot.columns)]

            fig = go.Figure(go.Heatmap(
                z=pivot.values,
                x=[f"{h:02d}:00" for h in pivot.columns],
                y=pivot.index.tolist(),
                colorscale=colorscale,
                zmid=zmid,
                showscale=True,
                hoverongaps=False,
                hovertemplate="День: %{y}<br>Час: %{x}<br>Значение: %{z:.2f}<extra></extra>",
            ))
            fig.update_layout(
                height=340,
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                font=dict(family="IBM Plex Mono", color="#e2e8f0", size=11),
                margin=dict(l=8, r=8, t=28, b=8),
                xaxis=dict(title="Час (UTC)", tickangle=-45),
                yaxis=dict(title="День недели", autorange="reversed"),
            )
            st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})

            st.caption("🟢 Прибыльные периоды  🔴 Убыточные периоды  ⬛ Нет сделок")

# ════════════════════════════════════════════════════════════════════════════
# PAGE: CHARTS
# ════════════════════════════════════════════════════════════════════════════
elif "Графики" in page:
    st.markdown("## 📈 Графики сделок")

    all_tr = repo.get_all(limit=2000)
    if not all_tr:
        st.info("Нет сделок в базе. Добавь первую сделку!")
        st.stop()

    df_all = pd.DataFrame([t.to_dict() for t in all_tr])

    # ── Режим просмотра ──────────────────────────────────────────────────────
    view_mode = st.radio(
        "Режим:", ["Одна сделка", "Все сделки по инструменту"],
        horizontal=True
    )

    st.divider()

    # ── Параметры ────────────────────────────────────────────────────────────
    ctrl1, ctrl2, ctrl3, ctrl4 = st.columns([2, 1, 1, 1])

    if view_mode == "Одна сделка":
        # Список сделок для выбора
        trade_labels = [
            f"#{t['id']}  {t['symbol']}  {t['direction'].upper()}  "
            f"@ {t['entry_price']}  "
            f"{'✅' if (t.get('net_pnl') or 0) > 0 else '❌' if t.get('net_pnl') is not None else '⏳'}"
            f"  {(t.get('net_pnl') or 0):+.2f}$" if t.get('net_pnl') is not None else
            f"#{t['id']}  {t['symbol']}  {t['direction'].upper()}  @ {t['entry_price']}  ⏳ open"
            for t in df_all.to_dict("records")
        ]
        selected_label = ctrl1.selectbox("Сделка:", trade_labels)
        selected_idx   = int(selected_label.split("#")[1].split(" ")[0]) - 1
        # Найти нужную сделку по id
        sel_id = int(selected_label.lstrip("#").split(" ")[0])
        trade_row = df_all[df_all["id"] == sel_id].iloc[0].to_dict()

    else:
        symbols = sorted(df_all["symbol"].dropna().unique().tolist())
        sel_sym = ctrl1.selectbox("Инструмент:", symbols)
        trade_row = None  # multi mode

    timeframe = ctrl2.selectbox(
        "Таймфрейм:", ["5m", "15m", "30m", "1h", "4h", "1d"],
        index=3  # default 1h
    )
    bars = ctrl3.select_slider(
        "Свечей:", options=[100, 150, 200, 300, 500], value=200
    )
    show_vol = ctrl4.checkbox("Объём", value=True)

    # ── Загрузка данных ──────────────────────────────────────────────────────
    symbol_to_load = trade_row["symbol"] if view_mode == "Одна сделка" else sel_sym
    open_time_val  = trade_row.get("open_time") if view_mode == "Одна сделка" else None
    around = pd.to_datetime(open_time_val).to_pydatetime() if open_time_val else None

    with st.spinner(f"Загружаю свечи {symbol_to_load} [{timeframe}]..."):
        candle_data = chart_engine.get_candles(
            symbol=symbol_to_load,
            timeframe=timeframe,
            bars=bars,
            around_time=around,
        )

    # ── Статус источника данных ──────────────────────────────────────────────
    source_colors = {"yfinance": "🟢", "tvdatafeed": "🔵", "synthetic": "🟡"}
    source_emoji  = source_colors.get(candle_data.source, "⚪")
    st.caption(
        f"{source_emoji} Источник: **{candle_data.source}**  ·  "
        f"Загружено свечей: **{len(candle_data.df)}**  ·  "
        f"Инструмент: **{symbol_to_load}** [{timeframe}]"
    )
    if candle_data.source == "synthetic":
        st.warning(
            "⚠️ Показаны **синтетические** свечи — реальные данные недоступны. "
            "Установи `yfinance` (`pip install yfinance`) для реальных котировок.",
            icon="⚠️"
        )

    # ── Построение графика ───────────────────────────────────────────────────
    if view_mode == "Одна сделка":
        fig = build_trade_chart(
            df=candle_data.df,
            trade=trade_row,
            source=candle_data.source,
            show_volume=show_vol,
        )
        fig.update_layout(height=520)
        st.plotly_chart(fig, use_container_width=True,
                        config={"scrollZoom": True, "displayModeBar": True,
                                "modeBarButtonsToRemove": ["lasso2d", "select2d"]})

        # ── Карточка сделки под графиком ─────────────────────────────────────
        st.divider()
        st.markdown("#### Детали сделки")
        c1, c2, c3, c4, c5, c6 = st.columns(6)
        c1.metric("Символ",    trade_row.get("symbol", "—"))
        c2.metric("Направление", (trade_row.get("direction") or "—").upper())
        c3.metric("Вход",      f"{trade_row.get('entry_price', '—')}")
        c4.metric("SL",        f"{trade_row.get('sl_price') or '—'}")
        c5.metric("TP",        f"{trade_row.get('tp_price') or '—'}")

        pnl_val = trade_row.get("net_pnl")
        rr_val  = trade_row.get("risk_reward") or trade_row.get("planned_rr")
        c6.metric("Net P&L",   f"{pnl_val:+.2f}$" if pnl_val is not None else "—")

        c7, c8, c9, c10 = st.columns(4)
        c7.metric("Pips",    trade_row.get("pips") or "—")
        c8.metric("R:R",     f"{rr_val:.2f}" if rr_val else "—")
        c9.metric("Сессия",  trade_row.get("trading_session") or "—")
        c10.metric("Тег",    trade_row.get("strategy_tag") or "—")

        if trade_row.get("comment"):
            st.markdown(f"**Комментарий:** {trade_row['comment']}")

    else:
        # Multi-trade view
        sym_trades = df_all[df_all["symbol"] == sel_sym].to_dict("records")
        closed_trades = [t for t in sym_trades if t.get("exit_price")]

        fig = build_multi_chart(
            df=candle_data.df,
            trades=closed_trades,
            source=candle_data.source,
        )
        fig.update_layout(
            height=560,
            title=dict(
                text=f"{sel_sym}  ·  {len(sym_trades)} сделок  ·  "
                     f"{len(closed_trades)} закрытых",
                font=dict(size=12, color="#e2e8f0", family="IBM Plex Mono"),
            )
        )
        st.plotly_chart(fig, use_container_width=True,
                        config={"scrollZoom": True, "displayModeBar": True,
                                "modeBarButtonsToRemove": ["lasso2d", "select2d"]})

        # Мини-таблица сделок под графиком
        st.divider()
        st.markdown(f"#### Сделки по {sel_sym}")
        show_cols = ["id", "direction", "entry_price", "exit_price",
                     "sl_price", "tp_price", "lot_size", "net_pnl",
                     "pips", "planned_rr", "trading_session", "open_time"]
        show_cols = [c for c in show_cols if c in df_all.columns]
        sym_df    = df_all[df_all["symbol"] == sel_sym][show_cols]

        def _color_pnl(val):
            if pd.isna(val): return ""
            return "color: #00e5a0" if val > 0 else "color: #ff4d6d"

        st.dataframe(
            sym_df.style.applymap(_color_pnl, subset=["net_pnl"])
                        .format({"net_pnl": "{:+.2f}", "entry_price": "{:.5f}",
                                 "exit_price": "{:.5f}", "planned_rr": "{:.2f}"},
                                na_rep="—"),
            use_container_width=True, height=300,
        )

    # ── Подсказка по установке ────────────────────────────────────────────────
    with st.expander("ℹ️ Как подключить реальные котировки"):
        st.markdown("""
**Вариант 1 — yfinance (рекомендуется):**
```bash
pip install yfinance
```
Покрывает: форекс, крипто, акции, индексы, фьючерсы. Бесплатно, без регистрации.

---

**Вариант 2 — tvdatafeed (больше инструментов):**
```bash
pip install tvdatafeed
```
Использует гостевой режим TradingView. Иногда требует авторизации:
```python
# В файле .env добавь:
TV_USERNAME=your_tradingview_login
TV_PASSWORD=your_tradingview_password
```
Покрывает: всё что есть на TradingView (фьючерсы, криптобиржи, CFD).

---

**Поддерживаемые символы yfinance:**

| Наш формат | yfinance тикер |
|---|---|
| EURUSD | EURUSD=X |
| XAUUSD (GOLD) | GC=F |
| BTCUSD | BTC-USD |
| SPX500 | ^GSPC |
| NAS100 | ^NDX |
""")
