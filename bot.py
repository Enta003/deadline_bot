import asyncio
import html
import logging
import os
import re
import sys
from datetime import datetime

from aiogram import Bot, Dispatcher, types
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.filters import Command
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from dotenv import load_dotenv

import pytz

# Загрузка переменных окружения
load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
USER_ID = os.getenv("USER_ID")
# Необязательный прокси только для запросов в Telegram (api.telegram.org),
# например: TG_PROXY=socks5://127.0.0.1:10808
# Запросы к 100points.ru (api_client.py) всегда идут напрямую.
TG_PROXY = os.getenv("TG_PROXY") or None

# Настройка логирования
logging.basicConfig(level=logging.INFO, stream=sys.stdout)
logger = logging.getLogger(__name__)

if not BOT_TOKEN:
    logger.error("BOT_TOKEN не задан в переменных окружения!")
    sys.exit(1)

if TG_PROXY:
    logger.info("Telegram-трафик пойдёт через прокси: %s", TG_PROXY)
    bot = Bot(token=BOT_TOKEN, session=AiohttpSession(proxy=TG_PROXY))
else:
    logger.info("TG_PROXY не задан — подключение к Telegram напрямую.")
    bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

from api_client import api_client, TokenExpiredError


async def handle_token_expiration(chat_id: int):
    """Уведомление пользователя о необходимости обновить API_TOKEN при 401/403 ошибке."""
    text = (
        "⚠️ <b>Внимание: токен авторизации API устарел (ошибка 401/403)!</b>\n\n"
        "Пожалуйста, обновите значение <code>API_TOKEN</code> в файле <code>.env</code>."
    )
    try:
        await bot.send_message(chat_id=chat_id, text=text, parse_mode="HTML")
    except Exception:
        logger.exception("Не удалось отправить уведомление об истечении токена")


def _esc(value) -> str:
    """Экранирует текст для parse_mode='HTML' (чтобы «<», «>», «&» в названиях не ломали сообщение)."""
    return html.escape(str(value), quote=False)


# Статусы, при которых домашка уже сдана и не попадает в «Нужно сдать сегодня»
DONE_HOMEWORK_STATUSES = ("done", "checked", "accepted", "passed", "completed")

# Допустимые типы курсов для /lives: только годовые и дополнительные спецкурсы
ALLOWED_COURSE_TYPES = ("annual", "additional")


def is_course_allowed(course: dict) -> bool:
    """True для платных/годовых (annual) и дополнительных (additional) курсов.
    Бесплатные курсы/интенсивы (type == 'free') и летние школы исключаются."""
    course_type = (course.get("type") or "").strip().lower()
    title = (course.get("title") or "").lower()
    if course_type not in ALLOWED_COURSE_TYPES:
        return False
    if "бесплатн" in title or "летняя школа" in title:
        return False
    return True


def _parse_schedule_dt(date_str: str, tz):
    """Парсит дату из расписания (форматы API 100points) в aware datetime в нужном часовом поясе."""
    if not date_str:
        return None
    dt = None
    for fmt in (
        "%d.%m.%Y %H:%M:%S",
        "%d.%m.%Y %H:%M",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%d",
    ):
        try:
            dt = datetime.strptime(date_str, fmt)
            break
        except ValueError:
            continue
    if not dt:
        return None
    if dt.tzinfo is None:
        return tz.localize(dt)
    return dt.astimezone(tz)


def get_upcoming_schedule(schedule: list, now: datetime, tz) -> list:
    """Возвращает отсортированный список (datetime, item) ближайших занятий/дедлайнов (dt >= now)."""
    parsed_items = []
    for item in schedule or []:
        date_str = item.get("start_at") or item.get("end_at") or item.get("deadline")
        dt = _parse_schedule_dt(date_str, tz)
        if dt and dt >= now:
            parsed_items.append((dt, item))
    parsed_items.sort(key=lambda x: x[0])
    return parsed_items


def _is_homework_unsubmitted(hw: dict) -> bool:
    """Несданная домашка: статус не один из завершённых."""
    status = (hw.get("homework_status") or "").strip().lower()
    return status not in DONE_HOMEWORK_STATUSES


def _format_deadline_time(deadline_raw: str) -> str:
    """Достаёт точное время дедлайна (например, «23:59») из строки вида «2026-12-18 23:59:00»."""
    if not deadline_raw:
        return ""
    deadline_raw = str(deadline_raw).strip()
    for fmt in (
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%d.%m.%Y %H:%M:%S",
        "%d.%m.%Y %H:%M",
    ):
        try:
            return datetime.strptime(deadline_raw, fmt).strftime("%H:%M")
        except ValueError:
            continue
    # Фолбэк: ищем «HH:MM» в строке
    match = re.search(r"(\d{1,2}:\d{2})", deadline_raw)
    if match:
        return match.group(1).zfill(5)
    return ""


def format_today_homeworks_block(today_homeworks: list) -> str:
    """Формирует отдельный блок «🔥 Нужно сдать сегодня» для всех несданных ДЗ на сегодня."""
    unsubmitted = [hw for hw in (today_homeworks or []) if _is_homework_unsubmitted(hw)]
    if not unsubmitted:
        return ""

    text = "🔥 <b>Нужно сдать сегодня:</b>\n\n"
    for hw in unsubmitted:
        subject = hw.get("subject_title") or hw.get("course_title") or "Предмет"
        lesson = hw.get("lesson_title") or "Урок"
        time_str = _format_deadline_time(hw.get("deadline", ""))

        deadline_line = f"⏰ Дедлайн: <code>{_esc(time_str)}</code>\n" if time_str else "⏰ Дедлайн: сегодня\n"
        text += (
            f"📚 <b>{_esc(subject)}</b>\n"
            f"📝 {_esc(lesson)}\n"
            f"{deadline_line}\n"
        )
    return text


@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    """Обработчик команды /start"""
    user_name = message.from_user.first_name or "студент"
    await message.answer(
        f"Привет, {user_name}! 👋\n"
        "Я твой бот-помощник для трекинга дедлайнов и курсов на платформе 100points.\n\n"
        "Доступные команды:\n"
        "📅 /dd — показать дедлайны на сегодня и ближайшие дни\n"
        "❤️ /lives — показать список курсов и остаток жизней"
    )


@dp.message(Command("dd"))
async def cmd_deadlines(message: types.Message):
    """Обработчик команды /dd"""
    try:
        today_homeworks = await api_client.get_today_homeworks()
        schedule = await api_client.get_schedule()
        
        samara_tz = pytz.timezone("Europe/Samara")
        now = datetime.now(samara_tz)

        # Ближайшие занятия/дедлайны из расписания (уже отсортированы по времени)
        parsed_items = get_upcoming_schedule(schedule, now, samara_tz)

        # Блок «🔥 Нужно сдать сегодня» — самый верх сообщения
        today_block = format_today_homeworks_block(today_homeworks)

        schedule_block = ""
        if parsed_items:
            schedule_block = "📅 <b>Ближайшие занятия и дедлайны:</b>\n\n"
            for dt, item in parsed_items[:10]:
                subject_title = item.get("subject", {}).get("title") or item.get("subject_title") or "Предмет"
                lesson_title = item.get("title") or item.get("lesson_title") or "Урок"
                date_formatted = dt.strftime("%d.%m.%Y %H:%M")

                schedule_block += (
                    f"📚 <b>{_esc(subject_title)}</b>\n"
                    f"📝 {_esc(lesson_title)}\n"
                    f"⏳ Срок / Начало: <code>{date_formatted}</code>\n\n"
                )

        if not today_block and not schedule_block:
            await message.answer("🎉 Ура! Ближайших дедлайнов и занятий в расписании нет.")
            return

        text = today_block + schedule_block
        await message.answer(text.strip(), parse_mode="HTML")
    except TokenExpiredError:
        await handle_token_expiration(message.chat.id)
        await message.answer("⚠️ Токен API устарел. Уведомление отправлено.")
    except Exception as e:
        logger.exception("Ошибка при получении дедлайнов")
        await message.answer("⚠️ Не удалось получить список дедлайнов. Попробуйте позже.")


@dp.message(Command("lives"))
async def cmd_lives(message: types.Message):
    """Обработчик команды /lives (список годовых и спецкурсов, без бесплатных и летних)"""
    try:
        # Только платные/годовые (annual) и дополнительные спецкурсы (additional).
        # Бесплатные курсы и интенсивы (type == "free") исключаются полностью
        # (фильтр применяется и в API-клиенте, чтобы не тратить запросы user/info).
        courses = await api_client.get_my_courses(allowed_types=ALLOWED_COURSE_TYPES)
        courses = [c for c in courses if is_course_allowed(c)]
        
        if not courses:
            await message.answer("📚 У вас пока нет активных курсов.")
            return

        text = "<b>❤️ Ваши курсы и статус жизней:</b>\n\n"
        for course in courses:
            title = course.get("title", "Курс")
            subject = course.get("subject_title", "")
            count_total = course.get("count_lesson", 0)
            count_done = course.get("count_lesson_done", 0)
            
            lives_info = course.get("lives")
            lives_str = "Недоступно"
            if isinstance(lives_info, dict):
                is_active = lives_info.get("is_active", True)
                current = lives_info.get("current_count", 0)
                max_cnt = lives_info.get("max_count", 0)
                if is_active:
                    lives_str = f"❤️ {current} / {max_cnt}"
                else:
                    lives_str = "🛡 Отключены"
            elif isinstance(lives_info, int):
                lives_str = f"❤️ {lives_info}"

            text += (
                f"📖 <b>{_esc(title)}</b>\n"
                f"🏷 Предмет: {_esc(subject)}\n"
                f"✅ Пройдено уроков: {count_done} из {count_total}\n"
                f"Жизни: {lives_str}\n\n"
            )

        await message.answer(text, parse_mode="HTML")
    except TokenExpiredError:
        await handle_token_expiration(message.chat.id)
        await message.answer("⚠️ Токен API устарел. Уведомление отправлено.")
    except Exception as e:
        logger.exception("Ошибка при получении курсов")
        await message.answer("⚠️ Не удалось получить список курсов. Попробуйте позже.")


async def send_morning_digest():
    """Функция утренней сводки в 08:00 (Europe/Samara)"""
    if not USER_ID:
        logger.warning("USER_ID не задан в .env, утренняя сводка не может быть отправлена.")
        return

    chat_id = int(USER_ID)
    try:
        today_homeworks = await api_client.get_today_homeworks()
        schedule = await api_client.get_schedule()
        # В сводке показываем только годовые/дополнительные курсы (без бесплатных и летних)
        courses = await api_client.get_my_courses(allowed_types=ALLOWED_COURSE_TYPES)
        courses = [c for c in courses if is_course_allowed(c)]
        
        text = "🌅 <b>Доброе утро! Ваша сводка по учебе:</b>\n\n"
        
        samara_tz = pytz.timezone("Europe/Samara")
        now = datetime.now(samara_tz)

        # 1. Самый верх — горящие дедлайны на сегодня
        today_block = format_today_homeworks_block(today_homeworks)
        if today_block:
            text += today_block

        # 2. Ниже — ближайшие занятия/дедлайны из расписания
        parsed_items = get_upcoming_schedule(schedule, now, samara_tz)
        if parsed_items:
            text += "📅 <b>Ближайшие занятия и дедлайны:</b>\n"
            for dt, item in parsed_items[:5]:
                sub = item.get("subject", {}).get("title") or item.get("subject_title") or "Предмет"
                les = item.get("title") or item.get("lesson_title") or "Урок"
                time_val = dt.strftime("%d.%m.%Y %H:%M")
                text += f"• <b>{_esc(sub)}</b>: {_esc(les)} (до {time_val})\n"
            text += "\n"
        
        # 3. Курсы и жизни
        if courses:
            text += "❤️ <b>Курсы и жизни:</b>\n"
            for course in courses:
                title = course.get("title", "Курс")
                done = course.get("count_lesson_done", 0)
                total = course.get("count_lesson", 0)
                
                lives_info = course.get("lives")
                lives_str = ""
                if isinstance(lives_info, dict):
                    if lives_info.get("is_active", True):
                        lives_str = f" [❤️ {lives_info.get('current_count', 0)}/{lives_info.get('max_count', 0)}]"
                    else:
                        lives_str = " [🛡 отключены]"
                elif isinstance(lives_info, int):
                    lives_str = f" [❤️ {lives_info}]"
                
                text += f"• {_esc(title)} [{done}/{total}]{lives_str}\n"
            text += "\n"

        text += "Хорошего продуктивного дня! 💪"

        await bot.send_message(chat_id=chat_id, text=text, parse_mode="HTML")
        logger.info("Утренняя сводка успешно отправлена пользователю %s", chat_id)
    except TokenExpiredError:
        await handle_token_expiration(chat_id)
    except Exception as e:
        logger.exception("Ошибка при отправке утренней сводки")


async def main():
    timezone = pytz.timezone("Europe/Samara")
    scheduler = AsyncIOScheduler(timezone=timezone)
    
    # Утренняя сводка в 08:00 по Europe/Samara
    scheduler.add_job(send_morning_digest, "cron", hour=8, minute=0)
    scheduler.start()
    logger.info("Планировщик APScheduler запущен (время: Europe/Samara, 08:00).")

    await bot.delete_webhook(drop_pending_updates=True)
    logger.info("Бот запущен и готов к работе...")
    try:
        await dp.start_polling(bot)
    finally:
        scheduler.shutdown()
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logger.info("Бот остановлен.")