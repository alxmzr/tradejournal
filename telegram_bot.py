"""
Trading OS — Telegram Bot (Этап 2)
Принимает сделки текстом или CSV-файлом, сохраняет в БД, отвечает статистикой.

Команды:
  /start          — приветствие + инструкция
  /add <текст>    — добавить сделку текстом
  /stats          — краткая сводка по всем сделкам
  /today          — сделки за сегодня
  /last           — последние 5 сделок
  /close <id> <exit_price> [commission] — закрыть открытую сделку
  /help           — список команд

Или просто отправить текст — бот автоматически попытается распарсить сделку.
Для CSV — отправить файл .csv с заголовками.
"""

import os
import sys
import csv
import io
import logging
from datetime import datetime, date

# Добавляем корень проекта в путь
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    CallbackQueryHandler, ContextTypes, filters
)

from core.repository import TradeRepository
from core.parser import TradeParser

logging.basicConfig(
    format="%(asctime)s — %(name)s — %(levelname)s — %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Config — берётся из .env или переменных окружения
# ---------------------------------------------------------------------------
BOT_TOKEN   = os.getenv("TELEGRAM_BOT_TOKEN", "YOUR_TOKEN_HERE")
DB_PATH     = os.getenv("DB_PATH", "trading_journal.db")
ALLOWED_IDS = set(
    int(x) for x in os.getenv("ALLOWED_USER_IDS", "").split(",") if x.strip()
)

repo   = TradeRepository(DB_PATH)
parser = TradeParser()


# ---------------------------------------------------------------------------
# Auth middleware
# ---------------------------------------------------------------------------

def is_allowed(update: Update) -> bool:
    if not ALLOWED_IDS:
        return True  # если список пустой — разрешаем всем (для отладки)
    return update.effective_user.id in ALLOWED_IDS


# ---------------------------------------------------------------------------
# Formatters
# ---------------------------------------------------------------------------

def fmt_trade(t: dict) -> str:
    direction_emoji = "🟢" if t.get("direction") == "buy" else "🔴"
    pnl = t.get("net_pnl")
    pnl_str = f"  PnL: {'🟢' if pnl and pnl > 0 else '🔴'} {pnl:+.2f}$" if pnl is not None else ""
    rr = t.get("planned_rr")
    rr_str = f"  R:R: {rr}" if rr else ""
    return (
        f"{direction_emoji} #{t.get('id')}  {t.get('symbol')}  {t.get('direction', '').upper()}\n"
        f"  Вход: {t.get('entry_price')}  SL: {t.get('sl_price') or '—'}  TP: {t.get('tp_price') or '—'}\n"
        f"  Лот: {t.get('lot_size')}  Сессия: {t.get('trading_session') or '—'}{rr_str}{pnl_str}\n"
        f"  Тег: {t.get('strategy_tag') or '—'}  [{t.get('source')}]"
    )


def fmt_stats(stats: dict) -> str:
    if stats.get("total_trades", 0) == 0:
        return "📭 Сделок пока нет."
    pf = stats.get("profit_factor")
    pf_str = f"{pf:.2f}" if isinstance(pf, float) else "∞"
    return (
        f"📊 *Статистика*\n\n"
        f"Сделок: `{stats['total_trades']}`  ✅ {stats['winners']} / ❌ {stats['losers']}\n"
        f"Win Rate: `{stats['win_rate']}%`\n"
        f"Profit Factor: `{pf_str}`\n"
        f"Avg R:R: `{stats.get('avg_rr') or '—'}`\n"
        f"Avg Win: `{stats.get('avg_win', 0):+.2f}$`  Avg Loss: `{stats.get('avg_loss', 0):+.2f}$`\n"
        f"Итого Net P&L: `{stats.get('total_net_pnl', 0):+.2f}$`"
    )


# ---------------------------------------------------------------------------
# Handlers
# ---------------------------------------------------------------------------

async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update): return
    text = (
        "👋 *Trading OS Bot*\n\n"
        "Просто отправь сделку текстом:\n"
        "`EURUSD buy 1.0850 SL 1.0800 TP 1.0950 lot 0.1`\n\n"
        "Или с тегом стратегии:\n"
        "`GOLD buy 1920 SL 1900 TP 1960 0.2 #Rebound`\n\n"
        "📎 Можно прислать `.csv` файл с историей сделок.\n\n"
        "Команды: /stats /today /last /help"
    )
    await update.message.reply_text(text, parse_mode="Markdown")


async def cmd_help(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update): return
    text = (
        "📋 *Команды*\n\n"
        "/add `<текст>` — добавить сделку\n"
        "/close `<id> <цена> [комиссия]` — закрыть сделку\n"
        "/stats — общая статистика\n"
        "/today — сделки за сегодня\n"
        "/last — последние 5 сделок\n"
        "/symbols — статистика по инструментам\n"
        "/help — эта справка\n\n"
        "*Форматы ввода:*\n"
        "`EURUSD buy 1.0850 sl 1.08 tp 1.095 lot 0.1`\n"
        "`2024.01.15 14:30 EURUSD buy 0.10 1.0850 sl:1.08 tp:1.095`\n"
        "`Long BTCUSD @ 42000 | Stop 41000 | Target 44000`\n"
        "`/trade EURUSD B 1.0850 SL1.08 TP1.095 0.1`"
    )
    await update.message.reply_text(text, parse_mode="Markdown")


async def cmd_stats(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update): return
    stats = repo.get_summary_stats()
    await update.message.reply_text(fmt_stats(stats), parse_mode="Markdown")


async def cmd_last(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update): return
    trades = repo.get_all(limit=5)
    if not trades:
        await update.message.reply_text("📭 Сделок пока нет.")
        return
    lines = ["🕐 *Последние 5 сделок*\n"]
    for t in trades:
        lines.append(fmt_trade(t.to_dict()))
        lines.append("─" * 30)
    await update.message.reply_text("\n".join(lines), parse_mode="Markdown")


async def cmd_today(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update): return
    all_trades = repo.get_all(limit=200)
    today = date.today()
    todays = [t for t in all_trades
              if t.open_time and t.open_time.date() == today]
    if not todays:
        await update.message.reply_text("📭 Сегодня сделок нет.")
        return
    pnl_sum = sum((t.net_pnl or 0) for t in todays)
    lines = [f"📅 *Сегодня — {len(todays)} сделок*  PnL: `{pnl_sum:+.2f}$`\n"]
    for t in todays:
        lines.append(fmt_trade(t.to_dict()))
        lines.append("")
    await update.message.reply_text("\n".join(lines), parse_mode="Markdown")


async def cmd_symbols(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update): return
    data = repo.get_pnl_by_symbol()
    if not data:
        await update.message.reply_text("📭 Нет закрытых сделок.")
        return
    lines = ["📈 *По инструментам*\n"]
    for row in sorted(data, key=lambda x: x["total_pnl"], reverse=True):
        emoji = "🟢" if row["total_pnl"] >= 0 else "🔴"
        lines.append(
            f"{emoji} `{row['symbol']}` — {row['count']} сд. "
            f"PnL: `{row['total_pnl']:+.2f}$`  Avg: `{row['avg_pnl']:+.2f}$`"
        )
    await update.message.reply_text("\n".join(lines), parse_mode="Markdown")


async def cmd_add(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update): return
    text = " ".join(ctx.args)
    if not text:
        await update.message.reply_text("⚠️ Укажи текст сделки после /add")
        return
    await _process_trade_text(update, text, source="telegram")


async def cmd_close(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update): return
    if len(ctx.args) < 2:
        await update.message.reply_text(
            "Формат: `/close <id> <цена_выхода> [комиссия]`", parse_mode="Markdown"
        )
        return
    try:
        trade_id   = int(ctx.args[0])
        exit_price = float(ctx.args[1].replace(",", "."))
        commission = float(ctx.args[2].replace(",", ".")) if len(ctx.args) > 2 else 0.0
    except ValueError:
        await update.message.reply_text("❌ Ошибка формата. Пример: `/close 12 1.0920 2.5`")
        return

    trade = repo.close_trade(trade_id, exit_price, commission=commission)
    if not trade:
        await update.message.reply_text(f"❌ Сделка #{trade_id} не найдена.")
        return

    d = trade.to_dict()
    pnl = d.get("net_pnl") or 0
    emoji = "🟢" if pnl >= 0 else "🔴"
    await update.message.reply_text(
        f"{emoji} Сделка #{trade_id} закрыта\n"
        f"Выход: `{exit_price}`  Net PnL: `{pnl:+.2f}$`  Pips: `{d.get('pips', '—')}`",
        parse_mode="Markdown"
    )


# ---------------------------------------------------------------------------
# Free text message — auto-parse as trade
# ---------------------------------------------------------------------------

async def on_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update): return
    text = update.message.text.strip()
    # Ignore if it looks like a command
    if text.startswith("/"):
        return
    await _process_trade_text(update, text, source="telegram")


async def _process_trade_text(update: Update, text: str, source: str):
    """Parse text → save trade → send confirmation."""
    msg = await update.message.reply_text("⏳ Парсю сделку...")

    result = repo.add_from_text(text, source=source)

    if not result["success"]:
        errors = "\n".join(result.get("errors", ["Неизвестная ошибка"]))
        await msg.edit_text(
            f"❌ Не удалось распарсить:\n`{errors}`\n\n"
            f"Попробуй формат: `EURUSD buy 1.0850 SL 1.08 TP 1.095 lot 0.1`",
            parse_mode="Markdown"
        )
        return

    t = result["trade"]
    direction_emoji = "🟢" if t.get("direction") == "buy" else "🔴"
    rr_str = f"  R:R: `{result['planned_rr']}`" if result.get("planned_rr") else ""
    session_str = f"  Сессия: `{result.get('session') or '—'}`"

    reply = (
        f"✅ *Сделка добавлена* #{t['id']}\n\n"
        f"{direction_emoji} `{t['symbol']}` {t['direction'].upper()}\n"
        f"Вход: `{t['entry_price']}`"
        f"  SL: `{t.get('sl_price') or '—'}`"
        f"  TP: `{t.get('tp_price') or '—'}`\n"
        f"Лот: `{t.get('lot_size')}`{rr_str}{session_str}\n"
    )
    if t.get("strategy_tag"):
        reply += f"Тег: `{t['strategy_tag']}`\n"

    # Quick stats after adding
    stats = repo.get_summary_stats()
    reply += f"\n📊 Всего сделок: `{stats['total_trades']}`  WR: `{stats.get('win_rate', '—')}%`"

    # Inline buttons for quick actions
    keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton("📊 Статистика", callback_data="stats"),
        InlineKeyboardButton("📋 Последние", callback_data="last"),
    ]])

    await msg.edit_text(reply, parse_mode="Markdown", reply_markup=keyboard)


# ---------------------------------------------------------------------------
# CSV file upload
# ---------------------------------------------------------------------------

async def on_document(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update): return
    doc = update.message.document
    if not doc.file_name.endswith(".csv"):
        await update.message.reply_text("⚠️ Поддерживается только .csv файл.")
        return

    msg = await update.message.reply_text("📥 Получил CSV, обрабатываю...")
    file = await ctx.bot.get_file(doc.file_id)
    data = await file.download_as_bytearray()
    text = data.decode("utf-8", errors="replace")

    reader = csv.DictReader(io.StringIO(text))
    added, errors = 0, 0

    for row in reader:
        # Try to build a trade string from CSV columns
        trade_str = _csv_row_to_string(row)
        if not trade_str:
            errors += 1
            continue
        result = repo.add_from_text(trade_str, source="csv")
        if result["success"]:
            added += 1
        else:
            errors += 1

    await msg.edit_text(
        f"✅ CSV обработан\n"
        f"Добавлено: `{added}` сделок\n"
        f"Ошибок: `{errors}`",
        parse_mode="Markdown"
    )


def _csv_row_to_string(row: dict) -> str:
    """Convert a CSV row dict to a parseable trade string."""
    # Normalize keys to lowercase
    r = {k.lower().strip(): v.strip() for k, v in row.items() if v}

    # Common column name aliases
    symbol    = r.get("symbol") or r.get("pair") or r.get("instrument") or ""
    direction = r.get("direction") or r.get("type") or r.get("side") or ""
    entry     = r.get("entry") or r.get("open") or r.get("entry_price") or r.get("open_price") or ""
    sl        = r.get("sl") or r.get("stop") or r.get("stop_loss") or ""
    tp        = r.get("tp") or r.get("target") or r.get("take_profit") or ""
    lot       = r.get("lot") or r.get("lots") or r.get("size") or r.get("volume") or ""
    open_time = r.get("open_time") or r.get("time") or r.get("date") or ""
    close_time= r.get("close_time") or r.get("close") or ""
    exit_p    = r.get("exit") or r.get("close_price") or r.get("exit_price") or ""
    pnl       = r.get("pnl") or r.get("profit") or r.get("net_pnl") or ""
    tag       = r.get("tag") or r.get("strategy") or r.get("strategy_tag") or ""

    if not symbol or not direction or not entry:
        return ""

    parts = []
    if open_time: parts.append(open_time)
    parts += [symbol, direction, entry]
    if sl:  parts.append(f"sl:{sl}")
    if tp:  parts.append(f"tp:{tp}")
    if lot: parts.append(f"lot:{lot}")
    if pnl: parts.append(f"pnl:{pnl}")
    if tag: parts.append(f"#{tag.replace(' ', '_')}")

    return " ".join(parts)


# ---------------------------------------------------------------------------
# Callback buttons
# ---------------------------------------------------------------------------

async def on_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if query.data == "stats":
        stats = repo.get_summary_stats()
        await query.message.reply_text(fmt_stats(stats), parse_mode="Markdown")
    elif query.data == "last":
        trades = repo.get_all(limit=5)
        lines = ["🕐 *Последние 5 сделок*\n"]
        for t in trades:
            lines.append(fmt_trade(t.to_dict()))
        await query.message.reply_text("\n".join(lines), parse_mode="Markdown")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    if BOT_TOKEN == "YOUR_TOKEN_HERE":
        print("❌ Установи TELEGRAM_BOT_TOKEN в .env или переменных окружения!")
        print("   export TELEGRAM_BOT_TOKEN=123456:ABC-DEF...")
        return

    app = Application.builder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start",   cmd_start))
    app.add_handler(CommandHandler("help",    cmd_help))
    app.add_handler(CommandHandler("stats",   cmd_stats))
    app.add_handler(CommandHandler("last",    cmd_last))
    app.add_handler(CommandHandler("today",   cmd_today))
    app.add_handler(CommandHandler("symbols", cmd_symbols))
    app.add_handler(CommandHandler("add",     cmd_add))
    app.add_handler(CommandHandler("close",   cmd_close))
    app.add_handler(MessageHandler(filters.Document.FileExtension("csv"), on_document))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    app.add_handler(CallbackQueryHandler(on_callback))

    print("🤖 Бот запущен. Ctrl+C для остановки.")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
