# 📈 Trading OS — AI-Powered Local Trading Journal

Персональная торговая ОС: локальное хранение, ввод через Telegram или веб, продвинутая аналитика.

---

## Структура проекта

```
trading_os/
├── database/
│   ├── __init__.py
│   └── models.py          ← SQLite схема (SQLAlchemy)
├── core/
│   ├── __init__.py
│   ├── parser.py          ← Умный парсер форматов
│   └── repository.py      ← CRUD + аналитические запросы
├── dashboard/
│   └── app.py             ← Streamlit дашборд
├── telegram_bot/
│   └── bot.py             ← Telegram бот
├── test_parser.py
├── requirements.txt
├── .env.example
└── README.md
```

---

## Установка

```bash
# 1. Клонировать / скачать проект
cd trading_os

# 2. Установить зависимости
pip install -r requirements.txt

# 3. Скопировать .env файл
cp .env.example .env
# Открыть .env и заполнить токены
```

---

## Запуск дашборда

```bash
streamlit run dashboard/app.py
```

Откроется в браузере: http://localhost:8501

---

## Запуск Telegram бота

```bash
# Получить токен у @BotFather в Telegram
export TELEGRAM_BOT_TOKEN=123456:ABC-DEF...

# Опционально: ограничить доступ по user ID
export ALLOWED_USER_IDS=123456789

python telegram_bot/bot.py
```

### Команды бота:
| Команда | Описание |
|---------|----------|
| `/start` | Приветствие и инструкция |
| `/add <текст>` | Добавить сделку |
| `/close <id> <цена> [комиссия]` | Закрыть открытую сделку |
| `/stats` | Общая статистика |
| `/today` | Сделки за сегодня |
| `/last` | Последние 5 сделок |
| `/symbols` | P&L по инструментам |
| Просто текст | Авто-парсинг сделки |
| .csv файл | Импорт истории |

---

## Форматы ввода сделок

```
# Свободная форма
EURUSD buy 1.0850 SL 1.0800 TP 1.0950 lot 0.1 #Rebound

# MT4/MT5 история
2024.01.15 14:30 EURUSD buy 0.10 1.08500 sl: 1.0800 tp: 1.0950

# TradingView alert
Long BTCUSD @ 42000 | Stop 41000 | Target 44000 | Size 0.5

# Telegram быстрый
/trade EURUSD B 1.0850 SL1.0800 TP1.0950 0.1

# Компактный слэш
USDJPY sell 149.50/150.00/148.50 0.2

# Псевдонимы символов
GOLD buy 1920 SL 1900 TP 1960 0.2    → XAUUSD
BTC long 42500 stop 41000 target 45000 qty 0.1  → BTCUSD
```

---

## CSV импорт

Заголовки (регистронезависимые):
```
symbol, direction, entry, sl, tp, lot, open_time, pnl, tag
```

Пример `trades.csv`:
```csv
symbol,direction,entry,sl,tp,lot,open_time,pnl,tag
EURUSD,buy,1.0850,1.0800,1.0950,0.1,2024-01-15 14:30,25.50,Rebound
GBPUSD,sell,1.2700,1.2750,1.2600,0.05,2024-01-16 09:00,-12.00,Fakeout
XAUUSD,buy,1920,1900,1960,0.2,2024-01-17 11:00,40.00,Breakout
```

---

## Переменные окружения (.env)

```env
TELEGRAM_BOT_TOKEN=your_bot_token_here
ALLOWED_USER_IDS=123456789,987654321
DB_PATH=trading_journal.db
```

---

## Этапы разработки (Roadmap)

- [x] **Этап 1** — БД (SQLite/SQLAlchemy) + умный парсер (10/10 тестов)
- [x] **Этап 2** — Telegram бот (текст + CSV + команды)
- [x] **Этап 3** — Streamlit дашборд (equity curve, heatmap, аналитика)
- [ ] **Этап 4** — TradingView графики (TVDatafeed + свечи)
- [ ] **Этап 5** — AI анализатор + Google Drive бэкап
