#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import logging
import sqlite3
import threading
import uuid
from datetime import datetime, timedelta, time as dt_time
import pytz
import telebot
from telebot.types import KeyboardButton, ReplyKeyboardMarkup, InlineKeyboardMarkup, InlineKeyboardButton
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.executors.pool import ThreadPoolExecutor

# ============== CONFIG ==============
BOT_TOKEN = "8542334137:AAGDPpzw-bpN77aLQWRE7HMp-2CzGWCE8EA"
MASTER_CHAT_ID = 812362522
TZ = pytz.timezone("Europe/Berlin")
WORK_START_HOUR = 10
WORK_END_HOUR = 21
SLOT_MINUTES = 60
DAYS_AHEAD = 14
DB_PATH = "bookings.db"
# ===================================

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

bot = telebot.TeleBot(BOT_TOKEN)
sched = BackgroundScheduler(executors={'default': ThreadPoolExecutor(5)}, timezone=TZ)
sched.start()

# ============ DATABASE ============
def init_db():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    c = conn.cursor()

    c.execute("""
        CREATE TABLE IF NOT EXISTS users (
            tg_id INTEGER PRIMARY KEY,
            name TEXT,
            phone TEXT,
            created_at TEXT
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS bookings (
            id TEXT PRIMARY KEY,
            tg_id INTEGER,
            name TEXT,
            phone TEXT,
            slot_ts TEXT,
            created_at TEXT,
            status TEXT,
            service TEXT,
            duration INTEGER,
            root_id TEXT
        )
    """)
    conn.commit()
    return conn

db_conn = init_db()
db_lock = threading.Lock()

# ============ SETTINGS ============
SERVICES = {
    "Мини-тату": {"price": "от 2500₽", "duration": 1},
    "Средняя тату": {"price": "от 6000₽", "duration": 3},
    "Большая тату": {"price": "от 12000₽", "duration": 4},
    "Исправление старой тату": {"price": "от 4000₽", "duration": 2},
}

# ============ UTILS ============
def make_slot_datetimes(days_ahead=DAYS_AHEAD):
    result = []
    now = datetime.now(TZ)
    for d in range(days_ahead):
        day = (now + timedelta(days=d)).date()
        slots = []
        for hour in range(WORK_START_HOUR, WORK_END_HOUR):
            slot_dt = TZ.localize(datetime.combine(day, dt_time(hour=hour)))
            if slot_dt > now + timedelta(minutes=29):
                slots.append(slot_dt.isoformat())
        if slots:
            result.append((day.isoformat(), slots))
    return result

def is_slot_free(slot_iso):
    with db_lock:
        c = db_conn.cursor()
        c.execute("SELECT COUNT(1) FROM bookings WHERE slot_ts=? AND status='confirmed'", (slot_iso,))
        return c.fetchone()[0] == 0

def reserve_slots(tg_id, name, phone, slot_iso, service, duration):
    created_at = datetime.now(TZ).isoformat()
    start_dt = datetime.fromisoformat(slot_iso)
    root_id = str(uuid.uuid4())
    with db_lock:
        c = db_conn.cursor()
        # Проверка всех слотов
        for i in range(duration):
            dt_slot = start_dt + timedelta(hours=i)
            c.execute("SELECT COUNT(1) FROM bookings WHERE slot_ts=? AND status='confirmed'", (dt_slot.isoformat(),))
            if c.fetchone()[0] > 0:
                raise Exception(f"Слот {dt_slot.strftime('%H:%M')} уже занят")
        # Создаем все записи
        for i in range(duration):
            dt_slot = start_dt + timedelta(hours=i)
            bid = root_id if i == 0 else str(uuid.uuid4())
            c.execute("""
                INSERT INTO bookings (id, tg_id, name, phone, slot_ts, created_at, status, service, duration, root_id)
                VALUES (?, ?, ?, ?, ?, ?, 'confirmed', ?, ?, ?)
            """, (bid, tg_id, name, phone, dt_slot.isoformat(), created_at, service, duration, root_id))
        db_conn.commit()
    return root_id

def get_booking(booking_id):
    with db_lock:
        c = db_conn.cursor()
        c.execute("SELECT * FROM bookings WHERE id=?", (booking_id,))
        return c.fetchone()
def get_root_booking(root_id):
    with db_lock:
        c = db_conn.cursor()
        c.execute("SELECT * FROM bookings WHERE root_id=? AND id=root_id LIMIT 1")
        return c.fetchone()

def list_future_bookings():
    with db_lock:
        c = db_conn.cursor()
        now_iso = datetime.now(TZ).isoformat()
        c.execute("SELECT id, tg_id, name, phone, slot_ts, service, duration, root_id FROM bookings WHERE status='confirmed' AND slot_ts>? ORDER BY slot_ts", (now_iso,))
        return c.fetchall()

# ============ REMINDERS ============
def schedule_reminder(booking_id, slot_iso):
    slot_dt = datetime.fromisoformat(slot_iso)
    now = datetime.now(TZ)
    delta = slot_dt - now
    remind_dt = slot_dt - timedelta(hours=24) if delta > timedelta(hours=24) else now + timedelta(seconds=5)
    sched.add_job(send_reminder_job, "date", run_date=remind_dt, args=[booking_id])

def send_reminder_job(booking_id):
    b = get_booking(booking_id)
    if not b or b[6] != 'confirmed':
        return
    _, tg_id, _, _, slot_ts, _, _, service, duration, _ = b
    slot_dt = datetime.fromisoformat(slot_ts)
    human = slot_dt.strftime("%d.%m %H:%M")
    try:
        bot.send_message(tg_id, f"🔔 Напоминание: вы записаны на {service} — {human}.")
    except Exception as e:
        logger.warning("Reminder send failed: %s", e)

def notify_master_new_booking(booking):
    _, tg_id, name, phone, slot_ts, _, _, service, duration, _ = booking
    human = datetime.fromisoformat(slot_ts).strftime("%d.%m %H:%M")
    msg = (f"📅 Новая запись!\n"
           f"Имя: {name}\nТелефон: {phone}\n"
           f"Услуга: {service} (~{duration}ч)\n"
           f"Время: {human}\n"
           f"Клиент: @{bot.get_chat(tg_id).username or '—'}")
    bot.send_message(MASTER_CHAT_ID, msg)

def restore_scheduled_reminders():
    seen_roots = set()
    for bid, _, _, _, slot_ts, _, _, root_id in list_future_bookings():
        if root_id not in seen_roots:
            seen_roots.add(root_id)
            try:
                schedule_reminder(root_id, slot_ts)
            except Exception:
                pass

# ============ STATE ============
USER_STATE = {}

def set_state(uid, step, temp=None):
    USER_STATE[uid] = {'step': step, 'temp': temp or {}}

def clear_state(uid):
    USER_STATE.pop(uid, None)

def get_state(uid):
    return USER_STATE.get(uid, {'step': None, 'temp': {}})

# ============ BOT ============
@bot.message_handler(commands=['start', 'help'])
def handle_start(msg):
    kb = ReplyKeyboardMarkup(resize_keyboard=True)
    kb.add(KeyboardButton("Записаться"), KeyboardButton("Мои записи"))
    kb.add(KeyboardButton("Отправить контакт", request_contact=True))
    bot.send_message(msg.chat.id, "Привет! Я бот студии BlackLine Ink.\nВыберите действие:", reply_markup=kb)

@bot.message_handler(content_types=['contact'])
def handle_contact(msg):
    with db_lock:
        c = db_conn.cursor()
        c.execute("INSERT OR REPLACE INTO users VALUES (?, ?, ?, ?)", (msg.chat.id, msg.from_user.full_name, msg.contact.phone_number, datetime.now(TZ).isoformat()))
        db_conn.commit()
    bot.send_message(msg.chat.id, "✅ Контакт сохранён!")
    start_booking_flow(msg.chat.id)

@bot.message_handler(func=lambda m: m.text == "Записаться")
def on_book(m): start_booking_flow(m.chat.id)

@bot.message_handler(func=lambda m: m.text == "Мои записи")
def on_my(m): show_my_bookings(m.chat.id)

# ===== FLOW =====
def start_booking_flow(uid):
    with db_lock:
        c = db_conn.cursor()
        c.execute("SELECT phone FROM users WHERE tg_id=?", (uid,))
        if not c.fetchone():
            set_state(uid, 'await_phone')
            kb = ReplyKeyboardMarkup(resize_keyboard=True)
            kb.add(KeyboardButton("Отправить контакт", request_contact=True))
            bot.send_message(uid, "Пришлите ваш номер телефона.", reply_markup=kb)
            return
    show_service_selection(uid)
def show_service_selection(uid):
    set_state(uid, 'choosing_service')
    kb = InlineKeyboardMarkup(row_width=1)
    for name, info in SERVICES.items():
        kb.add(InlineKeyboardButton(f"{name} — {info['price']} (~{info['duration']}ч)", callback_data=f"service|{name}"))
    kb.add(InlineKeyboardButton("Отмена", callback_data="cancel"))
    bot.send_message(uid, "Выберите услугу:", reply_markup=kb)

def show_dates_keyboard(uid):
    set_state(uid, 'choosing_date', get_state(uid)['temp'])
    kb = InlineKeyboardMarkup()
    for day_iso, slots in make_slot_datetimes():
        if any(is_slot_free(s) for s in slots):
            label = datetime.fromisoformat(day_iso).strftime("%d %b %Y")
            kb.add(InlineKeyboardButton(label, callback_data=f"date|{day_iso}"))
    kb.add(InlineKeyboardButton("Отмена", callback_data="cancel"))
    bot.send_message(uid, "Выберите дату:", reply_markup=kb)

@bot.callback_query_handler(func=lambda c: True)
def router(call):
    uid, data = call.message.chat.id, call.data
    bot.answer_callback_query(call.id)
    if data == "cancel":
        clear_state(uid)
        bot.edit_message_text("❌ Отменено.", uid, call.message.message_id)
        return
    if data.startswith("service|"):
        service = data.split("|",1)[1]
        st = get_state(uid); st['temp']['service']=service; st['temp']['duration']=SERVICES[service]['duration']
        set_state(uid,'choosing_date',st['temp'])
        bot.edit_message_text(f"Вы выбрали: {service}\nТеперь выберите дату:", uid, call.message.message_id)
        show_dates_keyboard(uid)
    elif data.startswith("date|"):
        handle_date_selected(uid, call.message.message_id, data.split("|",1)[1])
    elif data.startswith("time|"):
        handle_time_selected(uid, call.message.message_id, data.split("|",1)[1])
    elif data.startswith("confirm|"):
        handle_confirm(uid, call.message.message_id, data.split("|",1)[1])
    elif data.startswith("cancelbk|"):
        cancel_booking(uid, data.split("|",1)[1], call.message.message_id)

def handle_date_selected(uid, msg_id, day_iso):
    st = get_state(uid)
    duration = st['temp']['duration']
    slots = next((s for d,s in make_slot_datetimes() if d==day_iso), [])
    kb = InlineKeyboardMarkup(row_width=3)
    for s in slots:
        dt = datetime.fromisoformat(s)
        if dt.hour + duration > WORK_END_HOUR: continue
        free = all(is_slot_free((dt+timedelta(hours=i)).isoformat()) for i in range(duration))
        label = dt.strftime("%H:%M") + ("" if free else " ✖️")
        kb.add(InlineKeyboardButton(label, callback_data=f"time|{s}"))
    kb.add(InlineKeyboardButton("Назад", callback_data="cancel"))
    bot.edit_message_text("Выберите время:", uid, msg_id, reply_markup=kb)

def handle_time_selected(uid, msg_id, slot_iso):
    st = get_state(uid)
    service, duration = st['temp']['service'], st['temp']['duration']
    dt = datetime.fromisoformat(slot_iso)
    if any(not is_slot_free((dt+timedelta(hours=i)).isoformat()) for i in range(duration)):
        bot.edit_message_text("❌ Время занято.", uid, msg_id)
        return show_dates_keyboard(uid)
    with db_lock:
        c = db_conn.cursor()
        c.execute("SELECT name, phone FROM users WHERE tg_id=?", (uid,))
        name, phone = c.fetchone()
    human = dt.strftime("%d.%m %H:%M")
    kb = InlineKeyboardMarkup()
    kb.add(InlineKeyboardButton("✅ Подтвердить", callback_data=f"confirm|{slot_iso}"))
    kb.add(InlineKeyboardButton("❌ Отмена", callback_data="cancel"))
    bot.edit_message_text(f"{service} — {human}\nДлительность: ~{duration}ч\nИмя: {name}\nТел: {phone}\nПодтвердить?", uid, msg_id, reply_markup=kb)
def handle_confirm(uid, msg_id, slot_iso):
    try:
        st = get_state(uid)
        service, duration = st['temp']['service'], st['temp']['duration']
        with db_lock:
            c = db_conn.cursor()
            c.execute("SELECT name, phone FROM users WHERE tg_id=?", (uid,))
            name, phone = c.fetchone()
        root_id = reserve_slots(uid, name, phone, slot_iso, service, duration)
        schedule_reminder(root_id, slot_iso)
        booking = get_booking(root_id)
        notify_master_new_booking(booking)
        human = datetime.fromisoformat(slot_iso).strftime("%d.%m %H:%M")
        kb = ReplyKeyboardMarkup(resize_keyboard=True)
        kb.add(KeyboardButton("Записаться"), KeyboardButton("Мои записи"))
        bot.send_message(uid, f"✅ Запись подтверждена: {service} — {human} (~{duration}ч).", reply_markup=kb)
        clear_state(uid)
    except Exception as e:
        logger.exception(e)
        bot.send_message(uid, "Ошибка при записи. Попробуйте позже.")

# ===== MY BOOKINGS =====
def show_my_bookings(uid):
    with db_lock:
        c = db_conn.cursor()
        c.execute("""
            SELECT DISTINCT root_id, MIN(slot_ts), service, duration
            FROM bookings WHERE tg_id=? AND status='confirmed'
            GROUP BY root_id ORDER BY MIN(slot_ts)
        """, (uid,))
        rows = c.fetchall()
    if not rows:
        bot.send_message(uid, "📭 Нет активных записей.")
        return
    kb = InlineKeyboardMarkup()
    for root_id, slot_ts, service, duration in rows:
        dt = datetime.fromisoformat(slot_ts)
        label = f"{service} — {dt.strftime('%d.%m %H:%M')} (~{duration}ч)"
        kb.add(InlineKeyboardButton(f"❌ Отменить {label}", callback_data=f"cancelbk|{root_id}"))
    bot.send_message(uid, "Ваши записи:", reply_markup=kb)

def cancel_booking(uid, root_id, msg_id):
    with db_lock:
        c = db_conn.cursor()
        # Помечаем все слоты как отменённые
        c.execute("UPDATE bookings SET status='cancelled' WHERE root_id=?", (root_id,))
        db_conn.commit()

        # Получаем данные о корневой записи
        c.execute("""
            SELECT slot_ts, service, phone
            FROM bookings
            WHERE root_id=?
            ORDER BY slot_ts LIMIT 1
        """, (root_id,))
        slot_ts, service, phone = c.fetchone()

    human = datetime.fromisoformat(slot_ts).strftime("%d.%m %H:%M")

    # Сообщение мастеру — с номером телефона!
    bot.send_message(
        MASTER_CHAT_ID,
        f"❌ Клиент {phone} отменил запись: {service}, {human}."
    )

    bot.edit_message_text("✅ Запись отменена.", uid, msg_id)


# ===== START =====
restore_scheduled_reminders()
logger.info("Bot started.")
bot.infinity_polling()