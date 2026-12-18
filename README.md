# Deadline Bot (Telegram-трекер дедлайнов для «100балльный репетитор»)

Telegram-бот для автоматического трекинга дедлайнов, домашних заданий, расписания и статуса жизней на образовательной платформе **«100балльный репетитор» (`100points.ru`)**. Бот работает в режиме 24/7 и присылает утренние сводки.

## Стек технологий

- **Python 3.10+** (рекомендуется 3.12)
- **aiogram 3.x** (асинхронный фреймворк для Telegram API)
- **aiohttp / aiohttp-socks** (асинхронные HTTP-запросы и поддержка SOCKS5-прокси)
- **httpx** (клиент для взаимодействия с API 100points)
- **APScheduler** (планировщик для ежедневных утренних сводок)
- **systemd** (управление службой на Linux VPS)

---

## Команды бота

- `/start` — приветствие и список доступных команд.
- `/dd` — показать горящие дедлайны на сегодня и ближайшие занятия/дедлайны из расписания.
- `/lives` — показать список актуальных курсов (годовые и дополнительные спецкурсы) и остаток жизней.

---

## Локальный запуск

1. Клонируйте репозиторий:
   ```bash
   git clone https://github.com/Enta003/deadline_bot.git
   cd deadline_bot
   ```

2. Создайте и активируйте виртуальное окружение:
   ```bash
   python -m venv .venv
   # Для Linux/macOS:
   source .venv/bin/activate
   # Для Windows (PowerShell):
   .venv\Scripts\Activate.ps1
   ```

3. Установите зависимости:
   ```bash
   pip install -r requirements.txt
   ```

4. Создайте файл `.env` на основе примера `.env.example`:
   ```bash
   cp .env.example .env
   ```
   Заполните переменные:
   - `BOT_TOKEN` — токен вашего Telegram-бота (от `@BotFather`).
   - `USER_ID` — ваш Telegram ID (куда отправлять утреннюю сводку).
   - `API_TOKEN` — токен авторизации (Bearer) с образовательной платформы 100points.
   - `TG_PROXY` *(опционально)* — SOCKS5-прокси для подключения к Telegram (например, `socks5://127.0.0.1:10808`).

5. Запустите бота:
   ```bash
   python bot.py
   ```

---

## Деплой на Linux VPS (Ubuntu 24.04 / 22.04) 24/7

Полная пошаговая инструкция по деплою на чистый сервер находится в файле [DEPLOY.md](DEPLOY.md).

### Краткий алгоритм:

1. Подготовьте сервер и создайте системного пользователя `deadlinebot`:
   ```bash
   sudo useradd --system --create-home --shell /usr/sbin/nologin deadlinebot
   ```

2. Скопируйте проект в `/opt/deadline_bot` и настройте виртуальное окружение:
   ```bash
   cd /opt/deadline_bot
   sudo python3 -m venv .venv
   sudo .venv/bin/pip install -r requirements.txt
   ```

3. Заполните `/opt/deadline_bot/.env` и установите права `chmod 600`.

4. Установите systemd-юнит для автоматического запуска и перезапуска при сбоях:
   ```bash
   sudo cp deadline_bot.service /etc/systemd/system/deadline_bot.service
   sudo systemctl daemon-reload
   sudo systemctl enable --now deadline_bot
   ```

5. Проверяйте логи:
   ```bash
   sudo journalctl -u deadline_bot -f
   ```
