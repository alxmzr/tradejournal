"""
Trading OS — AI Analyzer (Этап 5)
==================================
Два режима анализа:
  1. Анализ ОДНОЙ сделки — краткий вывод сразу после закрытия
  2. Анализ ПОРТФЕЛЯ — глубокий разбор всей торговли, поиск паттернов и тильта

Поддерживаемые провайдеры:
  - OpenAI (GPT-4o, GPT-4-turbo)  — через OPENAI_API_KEY
  - Ollama (Llama3, Mistral и др.) — локально, без интернета

Промпты написаны так, чтобы ИИ отвечал как опытный
трейдинг-психолог, а не как чат-бот.
"""

import os
import json
import logging
from typing import Optional, Dict, Any, List
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)


# ── Провайдеры ────────────────────────────────────────────────────────────────

class _OpenAIProvider:
    def __init__(self, api_key: str, model: str = "gpt-4o"):
        self.api_key = api_key
        self.model   = model

    def complete(self, system: str, user: str, max_tokens: int = 600) -> str:
        from openai import OpenAI
        client = OpenAI(api_key=self.api_key)
        resp = client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user",   "content": user},
            ],
            max_tokens=max_tokens,
            temperature=0.4,
        )
        return resp.choices[0].message.content.strip()


class _OllamaProvider:
    def __init__(self, model: str = "llama3", base_url: str = "http://localhost:11434"):
        self.model    = model
        self.base_url = base_url

    def complete(self, system: str, user: str, max_tokens: int = 600) -> str:
        import requests
        payload = {
            "model": self.model,
            "prompt": f"<system>{system}</system>\n\n{user}",
            "stream": False,
            "options": {"num_predict": max_tokens, "temperature": 0.4},
        }
        resp = requests.post(f"{self.base_url}/api/generate", json=payload, timeout=120)
        resp.raise_for_status()
        return resp.json().get("response", "").strip()


# ── Системный промпт — единый для обоих режимов ───────────────────────────────

SYSTEM_PROMPT = """Ты — персональный торговый коуч и риск-менеджер трейдера.
Твоя задача: давать честный, конкретный и actionable анализ.

Стиль:
- Краткость и конкретность: никаких общих слов
- Используй данные: цифры, проценты, паттерны
- Называй вещи своими именами: если есть тильт — скажи прямо
- Отвечай на русском языке
- Структурируй ответ с заголовками (##), но без лишних заголовков
- Максимум 400 слов"""


# ── Промпты по режимам ────────────────────────────────────────────────────────

def _trade_analysis_prompt(trade: Dict[str, Any], recent_trades: List[Dict]) -> str:
    """Промпт для анализа одной сделки с контекстом последних N сделок."""

    direction  = trade.get("direction", "—").upper()
    symbol     = trade.get("symbol", "—")
    entry      = trade.get("entry_price", "—")
    exit_p     = trade.get("exit_price", "—")
    sl         = trade.get("sl_price", "—")
    tp         = trade.get("tp_price", "—")
    lot        = trade.get("lot_size", "—")
    net_pnl    = trade.get("net_pnl")
    pips       = trade.get("pips", "—")
    rr_actual  = trade.get("risk_reward", "—")
    rr_planned = trade.get("planned_rr", "—")
    session    = trade.get("trading_session", "—")
    day        = trade.get("day_of_week", "—")
    tag        = trade.get("strategy_tag", "нет тега")
    comment    = trade.get("comment") or "нет"
    deposit    = trade.get("deposit_at_open")

    pnl_str    = f"{net_pnl:+.2f}$" if net_pnl is not None else "нет данных"
    dep_str    = f"{deposit:.0f}$" if deposit else "неизвестен"

    # Риск в % от депозита (если известен)
    risk_pct = "неизвестен"
    if deposit and sl and entry and lot:
        try:
            pip_risk = abs(float(entry) - float(sl))
            risk_pct = f"{pip_risk / float(entry) * float(lot) * 100000 / deposit * 100:.1f}%"
        except Exception:
            pass

    # Контекст: последние сделки до этой
    recent_summary = ""
    if recent_trades:
        lines = []
        for t in recent_trades[-5:]:
            p = t.get("net_pnl")
            lines.append(
                f"  • {t.get('symbol')} {(t.get('direction') or '').upper()}"
                f"  PnL: {p:+.2f}$" if p is not None else
                f"  • {t.get('symbol')} {(t.get('direction') or '').upper()} (нет PnL)"
            )
        recent_summary = "Последние сделки перед этой:\n" + "\n".join(lines)

    return f"""Проанализируй эту сделку:

## Данные сделки
- Инструмент: {symbol}  Направление: {direction}
- Вход: {entry}  Выход: {exit_p}
- SL: {sl}  TP: {tp}  Лот: {lot}
- Net PnL: {pnl_str}  Pips: {pips}
- Плановый R:R: {rr_planned}  Фактический R:R: {rr_actual}
- Сессия: {session}  День: {day}
- Стратегия: {tag}
- Комментарий трейдера: {comment}
- Депозит: {dep_str}  Риск: {risk_pct}

{recent_summary}

Ответь на три вопроса:
1. **Качество входа** — был ли вход системным? Что говорит R:R?
2. **Качество выхода** — вышли вовремя или преждевременно/с опозданием?
3. **Риск-менеджмент** — размер позиции адекватен? Есть ли признаки тильта?

Закончи одной фразой **"Итог:"** — что конкретно улучшить в следующей сделке."""


def _portfolio_analysis_prompt(
    stats: Dict[str, Any],
    by_symbol: List[Dict],
    by_day: List[Dict],
    by_hour: List[Dict],
    by_session: List[Dict],
    recent_trades: List[Dict],
    by_tag: List[Dict],
) -> str:
    """Промпт для глубокого анализа всего портфеля."""

    # Форматируем статистику
    pf = stats.get("profit_factor")
    pf_str = f"{pf:.2f}" if isinstance(pf, float) else "∞"

    stats_block = f"""
Win Rate: {stats.get('win_rate', '—')}%
Profit Factor: {pf_str}
Avg R:R: {stats.get('avg_rr', '—')}
Total Net PnL: {stats.get('total_net_pnl', 0):+.2f}$
Avg Win: {stats.get('avg_win', 0):+.2f}$
Avg Loss: {stats.get('avg_loss', 0):+.2f}$
Всего сделок: {stats.get('total_trades', 0)}  Выигрышей: {stats.get('winners', 0)}  Проигрышей: {stats.get('losers', 0)}
"""

    # По инструментам
    sym_lines = "\n".join(
        f"  {r['symbol']}: {r['count']} сд.  PnL {r['total_pnl']:+.2f}$  avg {r['avg_pnl']:+.2f}$"
        for r in sorted(by_symbol, key=lambda x: x["total_pnl"], reverse=True)[:8]
    )

    # По дням — находим лучший и худший
    days_sorted = sorted(by_day, key=lambda x: x.get("total_pnl", 0), reverse=True)
    best_day    = days_sorted[0]["day"] if days_sorted else "—"
    worst_day   = days_sorted[-1]["day"] if days_sorted else "—"
    day_lines   = "\n".join(f"  {r['day']}: {r.get('total_pnl', 0):+.2f}$" for r in days_sorted)

    # По сессиям
    sess_lines = "\n".join(
        f"  {r.get('session', r.get('trading_session', '—'))}: {r.get('total_pnl', 0):+.2f}$"
        for r in sorted(by_session, key=lambda x: x.get("total_pnl", 0), reverse=True)
    ) if by_session else "нет данных"

    # По часам — топ-3 прибыльных и убыточных
    hours_sorted = sorted(by_hour, key=lambda x: x.get("total_pnl", 0), reverse=True)
    best_hours  = ", ".join(f"{r['hour']}:00" for r in hours_sorted[:3]) or "—"
    worst_hours = ", ".join(f"{r['hour']}:00" for r in hours_sorted[-3:]) or "—"

    # По стратегиям
    tag_lines = "\n".join(
        f"  {r['tag']}: WR {r['win_rate']:.0f}%  PnL {r['total_pnl']:+.2f}$"
        for r in sorted(by_tag, key=lambda x: x["total_pnl"], reverse=True)[:6]
    ) if by_tag else "теги не используются"

    # Тильт-детектор: серии убытков
    tilt_signals = _detect_tilt_signals(recent_trades)
    tilt_block   = "\n".join(f"  ⚠ {s}" for s in tilt_signals) if tilt_signals else "  Признаков тильта не обнаружено"

    return f"""Проведи глубокий анализ торговли трейдера.

## Общая статистика
{stats_block}

## P&L по инструментам
{sym_lines if sym_lines else "нет данных"}

## P&L по дням недели
{day_lines}
Лучший день: {best_day}  Худший: {worst_day}

## P&L по сессиям
{sess_lines}
Лучшие часы: {best_hours}  Худшие: {worst_hours}

## Стратегии
{tag_lines}

## Тильт-сигналы (автоматическое определение)
{tilt_block}

Дай развёрнутый анализ по пяти блокам:

### 1. Сильные стороны
Что работает хорошо — конкретные инструменты, сессии, стратегии.

### 2. Слабые места
Где трейдер теряет деньги — паттерны убытков.

### 3. Психологический профиль
Есть ли признаки тильта, overtrading, нарушения риск-менеджмента?

### 4. Приоритеты улучшения
Топ-3 конкретных изменения, которые дадут максимальный эффект.

### 5. Фокус на следующей неделе
Одно конкретное правило/ограничение, которое нужно ввести прямо сейчас."""


def _detect_tilt_signals(trades: List[Dict]) -> List[str]:
    """
    Алгоритмическое (без ИИ) определение тильт-паттернов.
    Возвращает список строк-предупреждений.
    """
    if len(trades) < 3:
        return []

    signals = []
    pnl_list = [t.get("net_pnl") for t in trades if t.get("net_pnl") is not None]
    lot_list  = [t.get("lot_size") for t in trades if t.get("lot_size")]

    # 1. Серия убытков → увеличение лота
    for i in range(2, len(trades)):
        t0, t1, t2 = trades[i-2], trades[i-1], trades[i]
        p0 = t0.get("net_pnl") or 0
        p1 = t1.get("net_pnl") or 0
        l0 = t0.get("lot_size") or 0
        l2 = t2.get("lot_size") or 0
        if p0 < 0 and p1 < 0 and l2 > l0 * 1.4:
            signals.append(
                f"Серия 2+ убытков → увеличение лота на {(l2/l0-1)*100:.0f}% "
                f"(сделки #{t0.get('id')}–#{t2.get('id')}) — классический тильт"
            )
            break

    # 2. Серия из 3+ убытков подряд
    max_loss_streak = 0
    cur_streak = 0
    for p in pnl_list:
        if p < 0:
            cur_streak += 1
            max_loss_streak = max(max_loss_streak, cur_streak)
        else:
            cur_streak = 0
    if max_loss_streak >= 3:
        signals.append(f"Максимальная серия убытков: {max_loss_streak} подряд — проверь правило 3 убытков")

    # 3. Слишком много сделок в один день
    from collections import Counter
    days = []
    for t in trades:
        ot = t.get("open_time")
        if ot:
            try:
                day = str(ot)[:10]
                days.append(day)
            except Exception:
                pass
    day_counts = Counter(days)
    max_day, max_count = max(day_counts.items(), key=lambda x: x[1]) if day_counts else ("—", 0)
    avg_per_day = len(trades) / max(len(day_counts), 1)
    if max_count > avg_per_day * 2.5 and max_count >= 5:
        signals.append(
            f"Overtrading: {max_count} сделок за {max_day} "
            f"(среднее {avg_per_day:.1f}/день)"
        )

    # 4. Нарушение TP — преждевременный выход
    early_exits = 0
    for t in trades:
        tp = t.get("tp_price")
        ep = t.get("exit_price")
        entry = t.get("entry_price")
        pnl = t.get("net_pnl") or 0
        direction = t.get("direction")
        if tp and ep and entry and pnl > 0 and direction:
            potential = abs(tp - entry)
            actual    = abs(ep - entry)
            if potential > 0 and actual / potential < 0.6:
                early_exits += 1
    if early_exits >= 3:
        signals.append(
            f"Преждевременный выход из прибыльных сделок: {early_exits} случаев "
            f"(выход раньше TP в >60% потенциала)"
        )

    # 5. Средний лот больше 2% депозита
    for t in trades:
        lot = t.get("lot_size") or 0
        dep = t.get("deposit_at_open") or 0
        entry = t.get("entry_price") or 1
        if dep and lot:
            risk_usd = lot * 10 * entry * 0.001  # ~упрощённо
            risk_pct  = risk_usd / dep * 100
            if risk_pct > 5:
                signals.append(
                    f"Высокий риск на сделку: ~{risk_pct:.1f}% депозита "
                    f"(рекомендуется ≤2%)"
                )
                break

    return signals


# ── Основной класс ────────────────────────────────────────────────────────────

class AIAnalyzer:
    """
    Основной класс AI-анализатора.
    Работает с любым провайдером (OpenAI / Ollama).
    """

    def __init__(
        self,
        openai_api_key: Optional[str] = None,
        openai_model:   str = "gpt-4o",
        ollama_model:   str = "llama3",
        ollama_url:     str = "http://localhost:11434",
        provider:       str = "auto",   # "auto" | "openai" | "ollama"
    ):
        self._provider_name = provider
        self._openai_key    = openai_api_key or os.getenv("OPENAI_API_KEY", "")
        self._openai_model  = openai_model
        self._ollama_model  = ollama_model
        self._ollama_url    = ollama_url
        self._llm           = None   # lazy init

    # ── Public API ────────────────────────────────────────────────────────────

    @property
    def is_configured(self) -> bool:
        if self._openai_key and self._openai_key != "sk-...":
            return True
        # Проверяем Ollama
        try:
            import requests
            r = requests.get(f"{self._ollama_url}/api/tags", timeout=2)
            return r.status_code == 200
        except Exception:
            return False

    @property
    def provider_name(self) -> str:
        if self._provider_name != "auto":
            return self._provider_name
        if self._openai_key and self._openai_key not in ("", "sk-..."):
            return "openai"
        return "ollama"

    def analyze_trade(
        self,
        trade: Dict[str, Any],
        recent_trades: Optional[List[Dict]] = None,
    ) -> Dict[str, Any]:
        """
        Анализ одной сделки.
        Возвращает: {"feedback": str, "risk_flags": list, "tilt_signals": list}
        """
        recent = recent_trades or []

        # Алгоритмический тильт-детектор (без ИИ, всегда работает)
        tilt_signals = _detect_tilt_signals(recent + [trade])

        # AI-часть (если настроена)
        ai_feedback = ""
        if self.is_configured:
            try:
                llm = self._get_llm()
                prompt = _trade_analysis_prompt(trade, recent)
                ai_feedback = llm.complete(SYSTEM_PROMPT, prompt, max_tokens=500)
            except Exception as e:
                ai_feedback = f"[AI недоступен: {e}]"
                logger.warning(f"AI analyze_trade failed: {e}")
        else:
            # Без ИИ — базовый алгоритмический разбор
            ai_feedback = self._rule_based_trade_analysis(trade)

        return {
            "feedback":     ai_feedback,
            "risk_flags":   json.dumps(tilt_signals, ensure_ascii=False),
            "tilt_signals": tilt_signals,
        }

    def analyze_portfolio(
        self,
        stats:       Dict[str, Any],
        by_symbol:   List[Dict],
        by_day:      List[Dict],
        by_hour:     List[Dict],
        by_session:  List[Dict],
        recent_trades: List[Dict],
        by_tag:      Optional[List[Dict]] = None,
    ) -> str:
        """
        Глубокий анализ всего портфеля.
        Возвращает markdown-текст с разбором.
        """
        if not self.is_configured:
            return self._rule_based_portfolio_analysis(
                stats, by_symbol, by_day, by_hour, recent_trades
            )

        try:
            llm    = self._get_llm()
            prompt = _portfolio_analysis_prompt(
                stats, by_symbol, by_day, by_hour, by_session,
                recent_trades, by_tag or []
            )
            return llm.complete(SYSTEM_PROMPT, prompt, max_tokens=900)
        except Exception as e:
            logger.warning(f"AI analyze_portfolio failed: {e}")
            return f"⚠️ AI недоступен: {e}\n\n" + self._rule_based_portfolio_analysis(
                stats, by_symbol, by_day, by_hour, recent_trades
            )

    # ── Rule-based fallback (без ИИ) ─────────────────────────────────────────

    def _rule_based_trade_analysis(self, trade: Dict) -> str:
        """Базовый анализ без ИИ — только правила."""
        lines = []
        pnl = trade.get("net_pnl") or 0
        rr_actual  = trade.get("risk_reward")
        rr_planned = trade.get("planned_rr")
        tp = trade.get("tp_price")
        ep = trade.get("exit_price")
        sl = trade.get("sl_price")
        entry = trade.get("entry_price") or 1

        if pnl > 0:
            lines.append("✅ **Прибыльная сделка.**")
            if rr_planned and rr_actual:
                ratio = rr_actual / rr_planned
                if ratio < 0.6:
                    lines.append(f"⚠️ Вышел раньше TP: получил {rr_actual:.1f}R из {rr_planned:.1f}R плановых ({ratio*100:.0f}%).")
                else:
                    lines.append(f"✅ Хорошее исполнение: {rr_actual:.1f}R из {rr_planned:.1f}R плановых.")
        else:
            lines.append("❌ **Убыточная сделка.**")
            if sl and ep and entry:
                sl_dist = abs(float(entry) - float(sl))
                ep_dist = abs(float(ep) - float(entry))
                if sl_dist > 0 and ep_dist > sl_dist * 1.1:
                    lines.append("⚠️ Выход ниже SL — возможно SL был сдвинут или проигнорирован.")

        if not trade.get("strategy_tag"):
            lines.append("💡 Рекомендую добавить тег стратегии для лучшей аналитики.")

        lines.append("\n*Для детального AI-анализа — добавь OPENAI_API_KEY в .env*")
        return "\n".join(lines)

    def _rule_based_portfolio_analysis(
        self,
        stats: Dict,
        by_symbol: List[Dict],
        by_day: List[Dict],
        by_hour: List[Dict],
        recent_trades: List[Dict],
    ) -> str:
        lines = ["## 📊 Алгоритмический анализ портфеля\n"]

        wr = stats.get("win_rate", 0)
        pf = stats.get("profit_factor")

        # Win rate
        if wr >= 55:
            lines.append(f"✅ Win Rate {wr}% — выше среднего.")
        elif wr >= 45:
            lines.append(f"⚠️ Win Rate {wr}% — нормально при хорошем R:R.")
        else:
            lines.append(f"❌ Win Rate {wr}% — низкий. Проверь качество входов.")

        # Profit factor
        if isinstance(pf, float):
            if pf >= 1.5:
                lines.append(f"✅ Profit Factor {pf:.2f} — система прибыльная.")
            elif pf >= 1.0:
                lines.append(f"⚠️ Profit Factor {pf:.2f} — небольшой перевес.")
            else:
                lines.append(f"❌ Profit Factor {pf:.2f} — система убыточна.")

        # Лучший и худший инструмент
        if by_symbol:
            best = max(by_symbol, key=lambda x: x["total_pnl"])
            worst = min(by_symbol, key=lambda x: x["total_pnl"])
            lines.append(f"\n**Лучший инструмент:** {best['symbol']} ({best['total_pnl']:+.2f}$)")
            lines.append(f"**Худший инструмент:** {worst['symbol']} ({worst['total_pnl']:+.2f}$)")

        # Лучший день
        if by_day:
            best_day = max(by_day, key=lambda x: x.get("total_pnl", 0))
            worst_day = min(by_day, key=lambda x: x.get("total_pnl", 0))
            lines.append(f"\n**Лучший день:** {best_day['day']} ({best_day.get('total_pnl', 0):+.2f}$)")
            lines.append(f"**Худший день:** {worst_day['day']} ({worst_day.get('total_pnl', 0):+.2f}$)")

        # Тильт
        tilt = _detect_tilt_signals(recent_trades)
        if tilt:
            lines.append("\n### ⚠️ Обнаруженные риск-сигналы")
            for s in tilt:
                lines.append(f"- {s}")

        lines.append("\n*Для AI-анализа добавь `OPENAI_API_KEY` или запусти `ollama` локально.*")
        return "\n".join(lines)

    # ── Internal ──────────────────────────────────────────────────────────────

    def _get_llm(self):
        if self._llm:
            return self._llm

        name = self.provider_name
        if name == "openai":
            self._llm = _OpenAIProvider(self._openai_key, self._openai_model)
        else:
            self._llm = _OllamaProvider(self._ollama_model, self._ollama_url)

        return self._llm
