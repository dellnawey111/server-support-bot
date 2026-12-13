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
class AdminStates(StatesGroup):
    waiting_for_reply = State()
    waiting_for_broadcast = State()
    waiting_for_buttons = State()

# Глобальные переменные
broadcast_message_id = None
broadcast_chat_id = None
broadcast_keyboard = None

# ═══════════════════════════════════════════════════════════
# БАЗА ДАННЫХ
# ═══════════════════════════════════════════════════════════
DB_PATH = '/app/users.db'

def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute('CREATE TABLE IF NOT EXISTS users (chat_id INTEGER PRIMARY KEY)')
    conn.execute('''CREATE TABLE IF NOT EXISTS tickets 
                    (admin_msg_id INTEGER PRIMARY KEY, user_id INTEGER, ticket_num INTEGER)''')
    conn.execute('CREATE TABLE IF NOT EXISTS counter (id INTEGER PRIMARY KEY, last_ticket INTEGER)')
    conn.execute('INSERT OR IGNORE INTO counter (id, last_ticket) VALUES (1, 1000)')
    conn.commit()
    conn.close()

def add_user(chat_id):
    conn = sqlite3.connect(DB_PATH)
    try:
        conn.execute('INSERT OR IGNORE INTO users (chat_id) VALUES (?)', (chat_id,))
        conn.commit()
    finally:
        conn.close()

def get_all_users():
    conn = sqlite3.connect(DB_PATH)
    users = conn.execute('SELECT chat_id FROM users').fetchall()
    conn.close()
    return [u[0] for u in users]

def get_next_ticket():
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute('UPDATE counter SET last_ticket = last_ticket + 1 WHERE id = 1')
    conn.commit()
    cursor.execute('SELECT last_ticket FROM counter WHERE id = 1')
    ticket = cursor.fetchone()[0]
    conn.close()
    return ticket

def save_ticket(admin_msg_id, user_id, ticket_num):
    conn = sqlite3.connect(DB_PATH)
    conn.execute('INSERT OR REPLACE INTO tickets (admin_msg_id, user_id, ticket_num) VALUES (?, ?, ?)', 
                 (admin_msg_id, user_id, ticket_num))
    conn.commit()
    conn.close()

init_db()

# ═══════════════════════════════════════════════════════════
# СИНХРОНИЗАЦИЯ (Слушаем сигнал от основного бота)
# ═══════════════════════════════════════════════════════════
@dp.message(F.text == "sync")
async def sync_message(message: Message):
    # Записываем пользователя в базу
    add_user(message.chat.id)
    # Сразу удаляем техническое сообщение "sync"
    try:
        await message.delete()
    except:
        pass

# ═══════════════════════════════════════════════════════════
# ПОЛЬЗОВАТЕЛИ
# ═══════════════════════════════════════════════════════════
@dp.message(CommandStart())
async def start_cmd(message: Message):
    if message.from_user.id != ADMIN_ID:
        add_user(message.chat.id)
        
    text = (
        '👋<b>Здравствуйте! Это официальная поддержка Server Invest.</b>\n\n'
        '❓<b>Если у вас возникла проблема или вопрос, пожалуйста, опишите её в одном сообщении. </b>\n\n'
        '📄<b>Прикрепите фото или видео (если есть), чтобы мы могли быстрее разобраться в ситуации.</b>\n\n'
        '👤<b>Обязательно укажите ваш ID (его можно скопировать в профиле в основном боте). Это ускорит решение вопроса.</b>\n\n'
        '✈️<b>Мы ответим вам в ближайшее время!</b>'
    )
    await message.answer(text)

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
        await message.answer("❌ Произошла ошибка при отправке.")
        print(f"Ошибка: {e}")

# ═══════════════════════════════════════════════════════════
# АДМИН: ОТВЕТ НА ТИКЕТ
# ═══════════════════════════════════════════════════════════
@dp.callback_query(F.data.startswith("reply_"))
async def reply_button_handler(callback: types.CallbackQuery, state: FSMContext):
    user_id = int(callback.data.split("_")[1])
    await state.update_data(reply_to_user=user_id)
    await state.set_state(AdminStates.waiting_for_reply)
    await callback.message.answer(f"Введите текст ответа для пользователя (ID: {user_id}):")
    await callback.answer()

@dp.message(AdminStates.waiting_for_reply, F.from_user.id == ADMIN_ID)
async def process_admin_reply(message: Message, state: FSMContext):
    if message.text == "/cancel":
        await state.clear()
        await message.answer("❌ Ответ отменен.")
        return
    data = await state.get_data()
    user_id = data.get('reply_to_user')
    if user_id:
        try:
            await bot.send_message(chat_id=user_id, text=message.text)
            await message.answer("✅ Ответ отправлен.")
        except Exception as e:
            await message.answer(f"❌ Не удалось отправить: {e}")
    await state.clear()

# ═══════════════════════════════════════════════════════════
# АДМИН: ПАНЕЛЬ И РАССЫЛКА
# ═══════════════════════════════════════════════════════════
@dp.message(Command("admin"), F.from_user.id == ADMIN_ID)
async def admin_panel(message: Message):
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📢 Сделать рассылку", callback_data="admin_broadcast")],
            [InlineKeyboardButton(text="🖥 Админ-панель сайта", url="https://server-invest.ru/admin")]
        ]
    )
    await message.answer("<b>👑 Админ-панель</b>\n\nВыберите действие:", reply_markup=keyboard)

@dp.callback_query(F.data == "admin_broadcast", F.from_user.id == ADMIN_ID)
async def start_broadcast(callback: types.CallbackQuery, state: FSMContext):
    await callback.message.answer(
        "Отправьте сообщение для рассылки (текст, фото или видео).\n"
        "Для отмены: /cancel"
    )
    await state.set_state(AdminStates.waiting_for_broadcast)
    await callback.answer()

@dp.message(AdminStates.waiting_for_broadcast, F.from_user.id == ADMIN_ID)
async def process_broadcast_message(message: Message, state: FSMContext):
    if message.text == "/cancel":
        await state.clear()
        await message.answer("❌ Отменено.")
        return

    global broadcast_message_id, broadcast_chat_id, broadcast_keyboard
    broadcast_message_id = message.message_id
    broadcast_chat_id = message.chat.id
    broadcast_keyboard = None

    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🚀 Отправить всем", callback_data="confirm_broadcast")],
            [InlineKeyboardButton(text="➕ Добавить кнопки", callback_data="add_buttons")],
            [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_broadcast")]
        ]
    )
    
    await message.answer(
        "✅ Сообщение сохранено!\n\n"
        "Вы можете добавить кнопки или сразу отправить.",
        reply_markup=keyboard
    )

@dp.callback_query(F.data == "add_buttons", F.from_user.id == ADMIN_ID)
async def ask_buttons(callback: types.CallbackQuery, state: FSMContext):
    await callback.message.answer(
        "Отправьте кнопки в формате (каждая с новой строки):\n"
        "<code>Текст | https://ссылка</code>\n\n"
        "Пример:\n"
        "<code>Купить | https://server-invest.ru</code>"
    )
    await state.set_state(AdminStates.waiting_for_buttons)
    await callback.answer()

@dp.message(AdminStates.waiting_for_buttons, F.from_user.id == ADMIN_ID)
async def process_buttons(message: Message, state: FSMContext):
    if message.text == "/cancel":
        await state.clear()
        await message.answer("❌ Отменено.")
        return
    try:
        lines = message.text.split("\n")
        keyboard = []
        for line in lines:
            if "|" in line:
                btn_text, btn_url = line.split("|", 1)
                keyboard.append([InlineKeyboardButton(text=btn_text.strip(), url=btn_url.strip())])
        
        if not keyboard:
            await message.answer("❌ Неверный формат. Используйте: Текст | Ссылка")
            return

        global broadcast_keyboard
        broadcast_keyboard = InlineKeyboardMarkup(inline_keyboard=keyboard)
        
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="🚀 Отправить всем", callback_data="confirm_broadcast")],
                [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_broadcast")]
            ]
        )
        await message.answer(f"✅ Добавлено {len(keyboard)} кнопок!\nНажмите 'Отправить всем'.", reply_markup=kb)
        await state.clear()
    except Exception as e:
        await message.answer(f"❌ Ошибка: {e}")

@dp.callback_query(F.data == "confirm_broadcast", F.from_user.id == ADMIN_ID)
async def execute_broadcast(callback: types.CallbackQuery, state: FSMContext):
    global broadcast_message_id, broadcast_chat_id, broadcast_keyboard
    
    if not broadcast_message_id:
        await callback.message.answer("❌ Сообщение не найдено.")
        await state.clear()
        return

    users = get_all_users()
    
    if not users:
        await callback.message.answer(
            "❌ В базе нет пользователей.\n\n"
            "Чтобы они появились, пользователи должны нажать <b>/start</b> в основном боте."
        )
        await state.clear()
        return

    await callback.message.answer(f"🚀 Рассылка для {len(users)} пользователей...")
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
    await callback.message.answer("❌ Отменено.")
    await callback.answer()

# ═══════════════════════════════════════════════════════════
# ЗАПУСК
# ═══════════════════════════════════════════════════════════
async def main():
    print("Бот поддержки запущен!")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())