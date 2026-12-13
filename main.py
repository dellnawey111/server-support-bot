import asyncio
import os
import sqlite3
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import CommandStart, Command
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, Message
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup

# ═══════════════════════════════════════════════════════════
# НАСТРОЙКИ
# ═══════════════════════════════════════════════════════════
BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
MAIN_BOT_TOKEN = os.getenv("MAIN_BOT_TOKEN")

bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
main_bot = Bot(token=MAIN_BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()

# Состояния
class BroadcastState(StatesGroup):
    waiting_for_message = State()
    waiting_for_buttons = State()

# Глобальные переменные для рассылки
broadcast_message_id = None
broadcast_chat_id = None
broadcast_keyboard = None

# ═══════════════════════════════════════════════════════════
# БАЗА ДАННЫХ
# ═══════════════════════════════════════════════════════════
def init_db():
    conn = sqlite3.connect('users.db')
    conn.execute('CREATE TABLE IF NOT EXISTS users (chat_id INTEGER PRIMARY KEY)')
    conn.execute('''CREATE TABLE IF NOT EXISTS tickets 
                    (admin_msg_id INTEGER PRIMARY KEY, user_id INTEGER, ticket_num INTEGER)''')
    conn.execute('CREATE TABLE IF NOT EXISTS counter (id INTEGER PRIMARY KEY, last_ticket INTEGER)')
    conn.execute('INSERT OR IGNORE INTO counter (id, last_ticket) VALUES (1, 1000)')
    conn.commit()
    conn.close()

def add_user(chat_id):
    conn = sqlite3.connect('users.db')
    try:
        conn.execute('INSERT OR IGNORE INTO users (chat_id) VALUES (?)', (chat_id,))
        conn.commit()
    finally:
        conn.close()

def get_all_users():
    conn = sqlite3.connect('users.db')
    users = conn.execute('SELECT chat_id FROM users').fetchall()
    conn.close()
    return [u[0] for u in users]

def get_next_ticket():
    conn = sqlite3.connect('users.db')
    cursor = conn.cursor()
    cursor.execute('UPDATE counter SET last_ticket = last_ticket + 1 WHERE id = 1')
    conn.commit()
    cursor.execute('SELECT last_ticket FROM counter WHERE id = 1')
    ticket = cursor.fetchone()[0]
    conn.close()
    return ticket

def save_ticket(admin_msg_id, user_id, ticket_num):
    conn = sqlite3.connect('users.db')
    conn.execute('INSERT OR REPLACE INTO tickets (admin_msg_id, user_id, ticket_num) VALUES (?, ?, ?)', 
                 (admin_msg_id, user_id, ticket_num))
    conn.commit()
    conn.close()

def get_user_by_admin_msg(admin_msg_id):
    conn = sqlite3.connect('users.db')
    res = conn.execute('SELECT user_id FROM tickets WHERE admin_msg_id = ?', (admin_msg_id,)).fetchone()
    conn.close()
    return res[0] if res else None

init_db()

# ═══════════════════════════════════════════════════════════
# ОБРАБОТЧИКИ ДЛЯ ПОЛЬЗОВАТЕЛЕЙ
# ═══════════════════════════════════════════════════════════
@dp.message(CommandStart())
async def start_cmd(message: Message):
    add_user(message.chat.id)
    
    EMOJI_HANDSHAKE = "5994750571041525522"
    EMOJI_QUESTION = "5873121512445187130"
    EMOJI_DOC = "5839323457015256759"
    EMOJI_USER = "5954175920506933873"
    EMOJI_PLANE = "5332423642850536254"

    welcome_text = (
        f'<tg-emoji emoji-id="{EMOJI_HANDSHAKE}">👋</tg-emoji><b>Здравствуйте! Это официальная поддержка Server Invest.</b>\n\n'
        f'<tg-emoji emoji-id="{EMOJI_QUESTION}">❓</tg-emoji><b>Если у вас возникла проблема или вопрос, пожалуйста, опишите её в одном сообщении. </b>\n\n'
        f'<tg-emoji emoji-id="{EMOJI_DOC}">📄</tg-emoji><b>Прикрепите фото или видео (если есть), чтобы мы могли быстрее разобраться в ситуации.</b>\n\n'
        f'<tg-emoji emoji-id="{EMOJI_USER}">👤</tg-emoji><b>Обязательно укажите ваш ID (его можно скопировать в профиле в основном боте). Это ускорит решение вопроса.</b>\n\n'
        f'<tg-emoji emoji-id="{EMOJI_PLANE}">✈️</tg-emoji><b>Мы ответим вам в ближайшее время!</b>'
    )
    await message.answer(welcome_text)

@dp.message(F.chat.type == "private", F.from_user.id != ADMIN_ID)
async def user_message(message: Message):
    ticket_num = get_next_ticket()
    username = f"@{message.from_user.username}" if message.from_user.username else f"ID: {message.from_user.id}"
    header_text = f"🎫 <b>Тикет #{ticket_num}</b>\n👤 От: {username}\n\n"
    
    try:
        header_msg = await bot.send_message(
            chat_id=ADMIN_ID,
            text=header_text,
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [InlineKeyboardButton(text="✍️ Ответить", callback_data=f"reply_{message.from_user.id}")]
                ]
            )
        )
        sent_msg = await bot.copy_message(
            chat_id=ADMIN_ID,
            from_chat_id=message.chat.id,
            message_id=message.message_id,
            reply_to_message_id=header_msg.message_id
        )
        save_ticket(sent_msg.message_id, message.from_user.id, ticket_num)
        save_ticket(header_msg.message_id, message.from_user.id, ticket_num)
        await message.answer(f"✅ Ваше обращение <b>#{ticket_num}</b> принято. Ожидайте ответа.")
    except Exception as e:
        await message.answer("❌ Произошла ошибка при отправке. Попробуйте позже.")
        print(f"Ошибка: {e}")

# ═══════════════════════════════════════════════════════════
# АДМИН-ПАНЕЛЬ И РАССЫЛКА
# ═══════════════════════════════════════════════════════════
@dp.message(Command("admin"), F.from_user.id == ADMIN_ID)
async def admin_panel(message: Message):
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📢 Сделать рассылку", callback_data="admin_broadcast")],
            [InlineKeyboardButton(text="🖥 Админ-панель сайта", url="https://server-invest.ru/admin")]
        ]
    )
    await message.answer("<b>👑 Добро пожаловать в админ-панель</b>\n\nВыберите действие:", reply_markup=keyboard)

@dp.callback_query(F.data == "admin_broadcast", F.from_user.id == ADMIN_ID)
async def start_broadcast(callback: types.CallbackQuery, state: FSMContext):
    await callback.message.answer(
        "Отправьте сообщение для рассылки.\n\n"
        "Вы можете отправить текст (с форматированием), фото или видео.\n\n"
        "После отправки появится кнопка <b>'Отправить всем'</b>.\n"
        "Для отмены: /cancel"
    )
    await state.set_state(BroadcastState.waiting_for_message)
    await callback.answer()

@dp.message(BroadcastState.waiting_for_message, F.from_user.id == ADMIN_ID)
async def process_broadcast_message(message: Message, state: FSMContext):
    if message.text == "/cancel":
        await state.clear()
        await message.answer("❌ Рассылка отменена.")
        return

    global broadcast_message_id, broadcast_chat_id, broadcast_keyboard
    broadcast_message_id = message.message_id
    broadcast_chat_id = message.chat.id
    broadcast_keyboard = None

    # Показываем кнопку запуска
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🚀 Отправить всем", callback_data="confirm_broadcast")],
            [InlineKeyboardButton(text="➕ Добавить кнопки", callback_data="add_buttons_to_broadcast")],
            [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_broadcast")]
        ]
    )
    
    await message.answer(
        "✅ Сообщение сохранено!\n\n"
        "Нажмите 'Отправить всем' для запуска рассылки или добавьте кнопки.",
        reply_markup=keyboard
    )
    await state.set_state(BroadcastState.waiting_for_buttons)

@dp.callback_query(F.data == "confirm_broadcast", F.from_user.id == ADMIN_ID)
async def execute_broadcast(callback: types.CallbackQuery, state: FSMContext):
    global broadcast_message_id, broadcast_chat_id, broadcast_keyboard
    
    if not broadcast_message_id:
        await callback.message.answer("❌ Сообщение не найдено. Начните заново.")
        await state.clear()
        return

    users = get_all_users()
    await callback.message.answer(f"🚀 Начинаю рассылку для {len(users)} пользователей...")

    success = 0
    failed = 0

    for chat_id in users:
        try:
            await main_bot.copy_message(
                chat_id=chat_id,
                from_chat_id=broadcast_chat_id,
                message_id=broadcast_message_id,
                reply_markup=broadcast_keyboard
            )
            success += 1
            await asyncio.sleep(0.05)
        except Exception as e:
            failed += 1
            print(f"Ошибка для {chat_id}: {e}")
            
    await callback.message.answer(f"✅ Рассылка завершена.\nУспешно: {success}\nОшибок: {failed}")
    
    # Сброс данных
    broadcast_message_id = None
    broadcast_chat_id = None
    broadcast_keyboard = None
    await state.clear()
    await callback.answer()

@dp.callback_query(F.data == "cancel_broadcast", F.from_user.id == ADMIN_ID)
async def cancel_broadcast(callback: types.CallbackQuery, state: FSMContext):
    global broadcast_message_id, broadcast_chat_id, broadcast_keyboard
    broadcast_message_id = None
    broadcast_chat_id = None
    broadcast_keyboard = None
    await state.clear()
    await callback.message.answer("❌ Рассылка отменена.")
    await callback.answer()

# ═══════════════════════════════════════════════════════════
# ОБРАБОТКА КНОПОК ДЛЯ РАССЫЛКИ
# ═══════════════════════════════════════════════════════════
@dp.callback_query(F.data == "add_buttons_to_broadcast", F.from_user.id == ADMIN_ID)
async def request_buttons(callback: types.CallbackQuery, state: FSMContext):
    await callback.message.answer(
        "Отправьте кнопки в формате (каждая с новой строки):\n"
        "<code>Текст кнопки | https://ссылка</code>\n\n"
        "Пример:\n"
        "<code>Купить | https://server-invest.ru\nПоддержка | https://t.me/serverinvestsupp_bot</code>\n\n"
        "Для отмены: /cancel"
    )
    await state.set_state(BroadcastState.waiting_for_buttons)
    await callback.answer()

@dp.message(BroadcastState.waiting_for_buttons, F.from_user.id == ADMIN_ID)
async def process_buttons(message: Message, state: FSMContext):
    if message.text == "/cancel":
        await state.clear()
        await message.answer("❌ Добавление кнопок отменено.")
        return

    try:
        lines = message.text.split("\n")
        keyboard = []
        for line in lines:
            if "|" in line:
                btn_text, btn_url = line.split("|", 1)
                keyboard.append([InlineKeyboardButton(text=btn_text.strip(), url=btn_url.strip())])
        
        if not keyboard:
            await message.answer("❌ Неверный формат. Используйте: <code>Текст | Ссылка</code>")
            return

        global broadcast_keyboard
        broadcast_keyboard = InlineKeyboardMarkup(inline_keyboard=keyboard)
        
        # Возвращаем кнопку запуска
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="🚀 Отправить всем", callback_data="confirm_broadcast")],
                [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_broadcast")]
            ]
        )
        
        await message.answer(
            f"✅ Добавлено {len(keyboard)} кнопок!\n\n"
            "Теперь нажмите 'Отправить всем' для запуска.",
            reply_markup=kb
        )
    except Exception as e:
        await message.answer(f"❌ Ошибка: {e}")

# ═══════════════════════════════════════════════════════════
# ОТВЕТЫ АДМИНА В ПОДДЕРЖКУ
# ═══════════════════════════════════════════════════════════
@dp.callback_query(F.data.startswith("reply_"))
async def reply_button_handler(callback: types.CallbackQuery):
    user_id = callback.data.split("_")[1]
    await callback.message.answer(f"Введите ответ для пользователя (ID: {user_id}):")
    await callback.answer()

@dp.message(F.chat.type == "private", F.from_user.id == ADMIN_ID)
async def admin_reply(message: Message, state: FSMContext):
    current_state = await state.get_state()
    if current_state is not None:
        return # Если мы в режиме рассылки, не обрабатываем как ответ

    if message.reply_to_message:
        original_msg_id = message.reply_to_message.message_id
        user_id = get_user_by_admin_msg(original_msg_id)
        
        if user_id:
            try:
                await bot.send_message(chat_id=user_id, text=message.text)
                await message.answer("✅ Ответ отправлен пользователю.")
            except Exception as e:
                await message.answer(f"❌ Не удалось отправить: {e}")
        else:
            await message.answer("❌ Не удалось найти пользователя для этого сообщения.")
    else:
        await message.answer("ℹ️ Чтобы ответить, используйте кнопку 'Ответить' или функцию Reply.")

async def main():
    print("Бот поддержки запущен!")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())