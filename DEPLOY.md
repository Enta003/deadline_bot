# Деплой Deadline Bot на Ubuntu VPS (запуск 24/7)

Инструкция для чистой Ubuntu 22.04 / 24.04. Все команды выполняются под пользователем с `sudo`.

## 1. Подготовка сервера

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y python3 python3-venv python3-pip rsync
```

Проверьте, что версия Python — 3.10+ (`aiogram>=3.17`):

```bash
python3 --version
```

## 2. Отдельный системный пользователь

Бот не должен работать от root или от пользователя с логином:

```bash
sudo useradd --system --create-home --shell /usr/sbin/nologin deadlinebot
```

## 3. Копирование проекта на сервер

Выполните **на локальной машине** (из папки проекта). Каталог `.idea`, `.git`, `.venv`, `__pycache__` и `.env` не переносим:

```bash
rsync -avz --delete \
  --exclude '.venv' --exclude 'venv' --exclude '__pycache__' \
  --exclude '.idea' --exclude '.git' --exclude '.env' \
  --exclude '*.pyc' --exclude '*.log' --exclude '*.db' \
  ./ user@SERVER_IP:/tmp/deadline_bot/
```

Затем **на сервере**:

```bash
sudo mv /tmp/deadline_bot /opt/deadline_bot
```

## 4. Виртуальное окружение и зависимости

```bash
cd /opt/deadline_bot
sudo python3 -m venv .venv
sudo .venv/bin/pip install --upgrade pip
sudo .venv/bin/pip install -r requirements.txt
```

## 5. Файл `.env`

Создаём из шаблона и заполняем только на сервере:

```bash
sudo cp /opt/deadline_bot/.env.example /opt/deadline_bot/.env
sudo nano /opt/deadline_bot/.env
```

Содержимое (подставьте свои значения):

```
BOT_TOKEN=123456789:AA...ваш_токен_от_BotFather
USER_ID=123456789
API_TOKEN=ваш_токен_API_100points
```

Права на файл — только для системного пользователя бота:

```bash
sudo chown -R deadlinebot:deadlinebot /opt/deadline_bot
sudo chmod 600 /opt/deadline_bot/.env
```

## 6. Установка systemd-юнита

```bash
sudo cp /opt/deadline_bot/deadline_bot.service /etc/systemd/system/deadline_bot.service
sudo systemctl daemon-reload
sudo systemctl enable --now deadline_bot
```

## 7. Проверка работы

```bash
# статус сервиса — должно быть active (running)
sudo systemctl status deadline_bot

# живой лог (Ctrl+C для выхода)
sudo journalctl -u deadline_bot -f
```

В логе должны появиться строки `Планировщик APScheduler запущен` и `Бот запущен и готов к работе...`.

После запуска отправьте боту в Telegram `/dd` и `/lives` — сообщения должны прийти. Если `/lives` отвечает «Токен API устарел» — обновите `API_TOKEN` в `.env` и перезапустите сервис:

```bash
sudo systemctl restart deadline_bot
```

## 8. Обновление кода

```bash
# локально: rsync из п.3 (без .env)
sudo systemctl restart deadline_bot
```

Если менялись зависимости — повторите п.4, затем `sudo systemctl restart deadline_bot`.

## 9. Полезные команды

| Действие | Команда |
|---|---|
| Статус | `sudo systemctl status deadline_bot` |
| Перезапуск | `sudo systemctl restart deadline_bot` |
| Остановка | `sudo systemctl stop deadline_bot` |
| Логи за сегодня | `sudo journalctl -u deadline_bot --since today` |
| Логи в реальном времени | `sudo journalctl -u deadline_bot -f` |

## Примечания

- Если в юните используется `User=deadlinebot`, а вы решили оставить запуск от другого пользователя — поправьте `User`/`Group` в `/etc/systemd/system/deadline_bot.service` и выполните `sudo systemctl daemon-reload && sudo systemctl restart deadline_bot`.
- Опция `EnvironmentFile=/opt/deadline_bot/.env` передаёт переменные в процесс; `bot.py` и `api_client.py` дополнительно читают `.env` через `python-dotenv`, поэтому запуск без systemd (например, `cd /opt/deadline_bot && .venv/bin/python bot.py`) тоже работает.
- Никогда не коммитьте `.env` в git: файл исключён в `.gitignore`.
