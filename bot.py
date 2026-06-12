import asyncio
import sqlite3
import logging
import sys
import time
import random
import aiohttp
from datetime import datetime, timedelta
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardMarkup, KeyboardButton

# --- TIZIM SOZLAMALARI ---
BOT_TOKEN = "8998984330:AAFltzJDf2H8bhWwpP3S5Q0vj9fPV8j2Lms"
ADMIN_ID = 6286460425
REVIEWS_CHANNEL = "@CryptoBozor"
P2P_CHANNEL = "@CryptoBozor_elonlar"
BOT_USERNAME = "CryptoBozor_bot"

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

# --- Ma'lumotlar bazasini sozlash ---
conn = sqlite3.connect('bot_database.db', check_same_thread=False)
cursor = conn.cursor()

cursor.execute('''CREATE TABLE IF NOT EXISTS users (user_id INTEGER PRIMARY KEY, first_name TEXT)''')
cursor.execute('''CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)''')
cursor.execute('''CREATE TABLE IF NOT EXISTS orders (order_id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, username TEXT, asset_name TEXT, amount REAL, total_price REAL, wallet TEXT, photo_id TEXT, status TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)''')
cursor.execute('''CREATE TABLE IF NOT EXISTS p2p_ads (ad_id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, username TEXT, first_name TEXT, category TEXT, title TEXT, price TEXT, desc TEXT, photo_id TEXT)''')

def add_column(table, column, col_type):
    try: cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_type}")
    except sqlite3.OperationalError: pass

add_column("users", "balance_uzs", "REAL DEFAULT 0")
add_column("users", "balance_usdt", "REAL DEFAULT 0")
add_column("users", "balance_stars", "REAL DEFAULT 0")
add_column("users", "balance_uc", "REAL DEFAULT 0")
add_column("users", "user_card", "TEXT DEFAULT 'Karta qo''shilmagan'")
add_column("users", "referrer_id", "INTEGER DEFAULT 0")
add_column("users", "last_bonus", "REAL DEFAULT 0") 
conn.commit()

# --- Standart sozlamalar ---
default_settings = {
    'card_number': '9860 1201 1844 0706', 'admin_name': 'Raxmonov N.',
    'usdt_sell_price': '12700', 'usdt_buy_price': '12300',  
    'ton_markup': '2000', 'ton_markdown': '1500',     
    'bot_ton_wallet': 'UQ...', 'bot_usdt_wallet': 'T...',
    'p2p_fee_percent': '5', 'ref_usdt': '0.01', 'ref_stars': '1', 'ref_uc': '0'
}
for key, value in default_settings.items():
    cursor.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (key, value))
conn.commit()

def get_setting(key):
    cursor.execute("SELECT value FROM settings WHERE key=?", (key,))
    res = cursor.fetchone()
    return res[0] if res else None

def update_setting(key, value):
    cursor.execute("UPDATE settings SET value=? WHERE key=?", (value, key))
    conn.commit()

# --- Ishlash Vaqtini Tekshirish (7:00 dan 22:00 gacha) ---
def check_working_hours():
    uz_time = datetime.utcnow() + timedelta(hours=5)
    return 7 <= uz_time.hour < 22

OFFLINE_ALERT_MSG = "🌙 Xizmat vaqtincha faol emas!\n\nBizning savdo bo'limlari ish vaqti: 07:00 dan 22:00 gacha.\n\nIltimos, shu vaqt oralig'ida qayta urinib ko'ring (Faqat Stars 24/7 ishlaydi) 😊"

# --- Jonli Kursni Olish (Tezlashtirilgan usul) ---
TON_CACHE = {'price': None, 'time': 0}
USDT_CACHE = {'price': None, 'time': 0}

async def get_usdt_price():
    current_time = time.time()
    if USDT_CACHE['price'] and (current_time - USDT_CACHE['time'] < 3600):
        return USDT_CACHE['price']
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get("https://cbu.uz/uz/arkhiv-kursov-valyut/json/", timeout=3) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    for item in data:
                        if item['Ccy'] == 'USD':
                            price = float(item['Rate'])
                            USDT_CACHE['price'] = price
                            USDT_CACHE['time'] = current_time
                            return price
    except: pass
    return USDT_CACHE['price'] or 12600.0

async def get_ton_price():
    current_time = time.time()
    if TON_CACHE['price'] and (current_time - TON_CACHE['time'] < 120):
        return TON_CACHE['price']
    usdt_base = await get_usdt_price()
    apis = [
        ("https://api.binance.com/api/v3/ticker/price?symbol=TONUSDT", lambda d: float(d['price'])),
        ("https://api.kucoin.com/api/v1/market/orderbook/level1?symbol=TON-USDT", lambda d: float(d['data']['price']))
    ]
    async with aiohttp.ClientSession() as session:
        for url, parser in apis:
            try:
                async with session.get(url, timeout=3) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        price_uzs = parser(data) * usdt_base
                        TON_CACHE['price'] = price_uzs
                        TON_CACHE['time'] = current_time
                        return price_uzs
            except: continue
    return TON_CACHE['price']

# --- Paketlar ro'yxati ---
uc_packages = {"uc_30":{"name":"🛡 30 UC","price":6000},"uc_60":{"name":"🛡 60 UC","price":12000},"uc_325":{"name":"🛡 325 UC","price":58500},"uc_660":{"name":"🛡 660 UC","price":116000},"uc_1800":{"name":"🛡 1800 UC","price":288500},"uc_3750":{"name":"🛡 3750 UC","price":576000}}
standoff_packages = {"so2_100":{"name":"🔫 100 Gold","price":15000},"so2_500":{"name":"🔫 500 Gold","price":70000},"so2_1000":{"name":"🔫 1000 Gold","price":135000},"so2_3000":{"name":"🔫 3000 Gold","price":390000}}
ml_packages = {"ml_86":{"name":"💎 86 Almos","price":14000},"ml_257":{"name":"💎 257 Almos","price":40000},"ml_706":{"name":"💎 706 Almos","price":105000},"ml_2195":{"name":"💎 2195 Almos","price":315000}}
sub_packages = {"sub_net_1":{"btn_text":"🎬 Netflix 1 oy: 50.000 so'm","name":"🎬 Netflix 1 oy Premium","price":50000},"sub_spo_1":{"btn_text":"🎧 Spotify 1 oy: 30.000 so'm","name":"🎧 Spotify 1 oy Premium","price":30000},"sub_yan_1":{"btn_text":"🟡 Yandex Plus 1 oy: 25.000 so'm","name":"🟡 Yandex Plus 1 oy","price":25000}}
stars_packages = {"stars_50":{"name":"⭐️ 50","price":11000},"stars_75":{"name":"⭐️ 75","price":16450},"stars_100":{"name":"⭐️ 100","price":22000},"stars_150":{"name":"⭐️ 150","price":33000},"stars_200":{"name":"⭐️ 200","price":44000},"stars_250":{"name":"⭐️ 250","price":55000},"stars_300":{"name":"⭐️ 300","price":66000},"stars_350":{"name":"⭐️ 350","price":77000},"stars_400":{"name":"⭐️ 400","price":88000},"stars_500":{"name":"⭐️ 500","price":110000},"stars_1000":{"name":"⭐️ 1000","price":220000}}
premium_packages = {"prem_1":{"btn_text":"💎 1 oylik Premium: 45.000 so'm","name":"💎 1 oy Premium","price":43000},"prem_3":{"btn_text":"💎 3 oylik Premium: 155.000 so'm","name":"💎 3 oy Premium","price":153000},"prem_6":{"btn_text":"💎 6 oylik Premium: 199.000 so'm","name":"💎 6 oy Premium","price":199000},"prem_12":{"btn_text":"💎 1 yillik Premium: 275.000 so'm","name":"💎 1 yillik Premium","price":275000}}
gift_packages = {"gift_13_1":{"name":"❤️ 13 stars","price":3300},"gift_13_2":{"name":"🧸 13 stars","price":3300},"gift_21_1":{"name":"🎁 21 stars","price":5500},"gift_21_2":{"name":"🌹 21 stars","price":5500},"gift_43_1":{"name":"🎂 43 stars","price":11000},"gift_43_2":{"name":"💐 43 stars","price":11000},"gift_85_1":{"name":"💎 85 stars","price":22000},"gift_85_2":{"name":"💍 85 stars","price":22000}}

# --- Holatlar ---
class OrderState(StatesGroup): 
    entering_amount = State()
    entering_wallet = State()
    choosing_payment = State()
    sending_receipt = State()
    confirming_order = State()

class P2PAdState(StatesGroup): category, title, price, desc, photo = State(), State(), State(), State(), State()
class P2PEscrowState(StatesGroup): role, item_name, price, partner = State(), State(), State(), State()
class AdminState(StatesGroup): setting_price_value, broadcasting, sending_proof, sending_withdraw_proof = State(), State(), State(), State()
class WalletState(StatesGroup): adding_card, depositing_amount, depositing_receipt, withdrawing_amount, entering_gift_username = State(), State(), State(), State(), State()

# --- Klaviaturalar ---
def main_reply_menu(): return ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="🔄 Yangilash")]], resize_keyboard=True)
def inline_cancel_only(): return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🚫 Bekor qilish", callback_data="cancel_action")]])

def main_menu_text():
    return ("<blockquote>💯 <a href='https://t.me/CryptoBozor'>@CryptoBozor</a> orqali barcha buyurtmalarni kuzatishingiz mumkin\n"
            "🚀 Biz bilan savdo qilish — ishonchli va tezkor.\n👇 Kerakli tugmani tanlang</blockquote>")

def main_inline_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💳 Hisobim / Profil", callback_data="my_wallet")],
        [InlineKeyboardButton(text="🎁 Kunlik Bonus", callback_data="daily_bonus")],
        [InlineKeyboardButton(text="💎 TON olish", callback_data="buy_asset_TON"), InlineKeyboardButton(text="💎 TON sotish", callback_data="sell_asset_TON")],
        [InlineKeyboardButton(text="💵 USDT olish", callback_data="buy_asset_USDT"), InlineKeyboardButton(text="💵 USDT sotish", callback_data="sell_asset_USDT")],
        [InlineKeyboardButton(text="⭐️ Stars xarid", callback_data="buy_menu_Stars"), InlineKeyboardButton(text="🎁 Gift (Sovg'a)", callback_data="buy_menu_Gift")],
        [InlineKeyboardButton(text="💠 Telegram Premium", callback_data="buy_menu_Premium"), InlineKeyboardButton(text="🔋 PUBG Mobile UC", callback_data="buy_menu_UC")],
        [InlineKeyboardButton(text="🎮 O'yinlarga Donat", callback_data="buy_menu_Games"), InlineKeyboardButton(text="🎬 Obuna xizmatlari", callback_data="buy_menu_Sub")],
        [InlineKeyboardButton(text="⚖️ P2P Market", callback_data="p2p_market"), InlineKeyboardButton(text="📈 Jonli Kurslar", callback_data="live_courses")],
        [InlineKeyboardButton(text="📊 Statistika", callback_data="menu_statistika"), InlineKeyboardButton(text="👨‍💻 Admin✍️", url="t.me/makhmudjonov16")] 
    ])

def wallet_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🏆 Savdogarlar reytingi", callback_data="trader_rating")],
        [InlineKeyboardButton(text="📥 Yechib olish (UZS)", callback_data="wallet_withdraw"), InlineKeyboardButton(text="📤 Hisob to'ldirish", callback_data="wallet_deposit")],
        [InlineKeyboardButton(text="🔄 USDT ni UZS ga almashtirish", callback_data="convert_usdt")],
        [InlineKeyboardButton(text="🎁 Stars yechish (Gift)", callback_data="withdraw_stars")],
        [InlineKeyboardButton(text="💳 Karta qo'shish", callback_data="wallet_add_card")],
        [InlineKeyboardButton(text="⬅️ Bosh menyu", callback_data="cancel_action")]
    ])

def p2p_market_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📝 E'lon berish (Sotish)", callback_data="p2p_post_ad")],
        [InlineKeyboardButton(text="🤝 Kafil (Garant) xizmati", callback_data="p2p_escrow")],
        [InlineKeyboardButton(text="📜 P2P Qoidalar", callback_data="p2p_rules")],
        [InlineKeyboardButton(text="⬅️ Orqaga", callback_data="cancel_action")]
    ])

def p2p_category_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🌀 User (Username)", callback_data="p2p_cat_user")],
        [InlineKeyboardButton(text="📡 Kanal / Guruh", callback_data="p2p_cat_channel")],
        [InlineKeyboardButton(text="🎮 O'yin Akkaunti", callback_data="p2p_cat_game")],
        [InlineKeyboardButton(text="🚫 Bekor qilish", callback_data="cancel_action")]
    ])

def build_grid_keyboard(packages_dict, cols=2):
    kb = []
    keys = list(packages_dict.keys())
    for i in range(0, len(keys), cols):
        row = []
        for j in range(cols):
            if i+j < len(keys):
                key = keys[i+j]
                item = packages_dict[key]
                row.append(InlineKeyboardButton(text=item.get("btn_text", f"{item['name']} - {item['price']} som"), callback_data=f"pkg_{key}"))
        kb.append(row)
    kb.append([InlineKeyboardButton(text="⬅️ Orqaga", callback_data="cancel_action")])
    return InlineKeyboardMarkup(inline_keyboard=kb)

# --- Bekor qilish va Yangilash ---
@dp.message(F.text == "🚫 Bekor qilish")
async def cancel_action(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer("Amaliyot bekor qilindi.", reply_markup=main_reply_menu())
    await message.answer(main_menu_text(), reply_markup=main_inline_menu(), parse_mode="HTML", disable_web_page_preview=True)

@dp.callback_query(F.data == "cancel_action")
async def cancel_inline_action(call: types.CallbackQuery, state: FSMContext):
    await state.clear()
    try: await call.answer("🚫 Amaliyot bekor qilindi!", show_alert=True)
    except: pass
    try: await call.message.delete()
    except: pass
    await bot.send_message(call.from_user.id, main_menu_text(), reply_markup=main_inline_menu(), parse_mode="HTML", disable_web_page_preview=True)

@dp.message(F.text == "🔄 Yangilash")
async def refresh_bot(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer("Menyu yangilandi 🔄", reply_markup=main_reply_menu())
    await message.answer(main_menu_text(), reply_markup=main_inline_menu(), parse_mode="HTML", disable_web_page_preview=True)

# --- Start & Referal ---
@dp.message(Command("start"))
async def start_handler(message: types.Message, state: FSMContext):
    await state.clear()
    user_id = message.from_user.id
    first_name = message.from_user.first_name or "Foydalanuvchi"
    cursor.execute("SELECT user_id FROM users WHERE user_id=?", (user_id,))
    exists = cursor.fetchone()
    
    if not exists:
        args = message.text.split()
        if len(args) > 1:
            try:
                ref_data = args[1].split('_')
                if len(ref_data) == 2:
                    ref_id = int(ref_data[0])
                    ref_type = ref_data[1]
                    if ref_id != user_id:
                        if ref_type == 'usdt':
                            amt = float(get_setting('ref_usdt'))
                            cursor.execute("UPDATE users SET balance_usdt = balance_usdt + ? WHERE user_id=?", (amt, ref_id))
                            conn.commit()
                            try: await bot.send_message(chat_id=ref_id, text=f"🎉 Taklif havolangiz orqali do'stingiz qo'shildi!\n🎁 Sizga {amt} USDT mukofot berildi!")
                            except: pass
                        elif ref_type == 'stars':
                            amt = float(get_setting('ref_stars'))
                            cursor.execute("UPDATE users SET balance_stars = balance_stars + ? WHERE user_id=?", (amt, ref_id))
                            conn.commit()
                            try: await bot.send_message(chat_id=ref_id, text=f"🎉 Taklif havolangiz orqali do'stingiz qo'shildi!\n🎁 Sizga {amt:,.0f} Stars mukofot berildi!")
                            except: pass
            except: pass
        cursor.execute("INSERT INTO users (user_id, first_name) VALUES (?, ?)", (user_id, first_name))
        conn.commit()
        
    await message.answer(main_menu_text(), reply_markup=main_inline_menu(), parse_mode="HTML", disable_web_page_preview=True)

# ========================================================
# KUNLIK BONUS TIZIMI
# ========================================================
@dp.callback_query(F.data == "daily_bonus")
async def daily_bonus_handler(call: types.CallbackQuery):
    cursor.execute("SELECT last_bonus FROM users WHERE user_id=?", (call.from_user.id,))
    res = cursor.fetchone()
    last_b = res[0] if res and res[0] else 0
    curr_t = time.time()
    
    if curr_t - last_b < 86400:
        left = 86400 - (curr_t - last_b)
        h = int(left // 3600)
        m = int((left % 3600) // 60)
        return await call.answer(f"⏳ Siz bugungi bonusni olgansiz!\nKeyingi bonusga: {h} soat, {m} daqiqa qoldi.", show_alert=True)
        
    rewards = ["uzs_500", "usdt_0.01", "stars_1", "uzs_100", "nothing"]
    weights = [0.2, 0.2, 0.2, 0.3, 0.1]
    chosen = random.choices(rewards, weights=weights, k=1)[0]
    
    msg = ""
    if chosen == "uzs_500":
        cursor.execute("UPDATE users SET balance_uzs = balance_uzs + 500, last_bonus = ? WHERE user_id=?", (curr_t, call.from_user.id))
        msg = "🎉 Tabriklaymiz!\nSizga 500 so'm kunlik bonus berildi."
    elif chosen == "uzs_100":
        cursor.execute("UPDATE users SET balance_uzs = balance_uzs + 100, last_bonus = ? WHERE user_id=?", (curr_t, call.from_user.id))
        msg = "🎉 Tabriklaymiz!\nSizga 100 so'm kunlik bonus berildi."
    elif chosen == "usdt_0.01":
        cursor.execute("UPDATE users SET balance_usdt = balance_usdt + 0.01, last_bonus = ? WHERE user_id=?", (curr_t, call.from_user.id))
        msg = "🎉 Tabriklaymiz!\nSizga 0.01 USDT kunlik bonus berildi."
    elif chosen == "stars_1":
        cursor.execute("UPDATE users SET balance_stars = balance_stars + 1, last_bonus = ? WHERE user_id=?", (curr_t, call.from_user.id))
        msg = "🎉 Tabriklaymiz!\nSizga 1 Stars kunlik bonus berildi."
    else:
        cursor.execute("UPDATE users SET last_bonus = ? WHERE user_id=?", (curr_t, call.from_user.id))
        msg = "😔 Afsuski, bugun omadingiz kelmadi.\nErtaga yana urinib ko'ring!"
        
    conn.commit()
    await call.answer(msg, show_alert=True)

# ========================================================
# ASOSIY MENU FUNKSIYALARI
# ========================================================
@dp.callback_query(F.data == "live_courses")
async def live_courses_handler(call: types.CallbackQuery):
    base_ton = await get_ton_price()
    usdt_sell = float(get_setting("usdt_sell_price"))
    if base_ton:
        text = (f"📈 <b>JONLI KURSLAR (Birja)</b>\n\n💎 1 TON ≈ {base_ton:,.0f} so'm\n💵 1 USDT = {usdt_sell:,.0f} so'm\n\n"
                f"<i>Izoh: Bular birjadagi sof narxlar. Savdo vaqtida botning ustamasi qo'shiladi.</i>")
    else: text = "⏳ Hozirda kurslarni yuklab olish imkoni bo'lmadi."
    await call.message.edit_text(text, parse_mode="HTML", reply_markup=inline_cancel_only())

@dp.callback_query(F.data == "menu_statistika")
async def statistika_handler(call: types.CallbackQuery):
    try:
        cursor.execute("SELECT COUNT(*) FROM orders WHERE status='tasdiqlandi'")
        count = cursor.fetchone()[0] or 0
        cursor.execute("SELECT COUNT(*) FROM users")
        total_users = cursor.fetchone()[0] or 0
        cursor.execute("SELECT SUM(total_price) FROM orders WHERE status='tasdiqlandi'")
        total_volume = cursor.fetchone()[0] or 0
        
        try:
            cursor.execute('''SELECT u.first_name, SUM(o.total_price) as total_spent FROM orders o JOIN users u ON o.user_id = u.user_id WHERE o.status='tasdiqlandi' AND o.created_at >= datetime('now', '-7 days') GROUP BY o.user_id ORDER BY total_spent DESC LIMIT 10''')
            top_users = cursor.fetchall()
        except:
            cursor.execute('''SELECT u.first_name, SUM(o.total_price) as total_spent FROM orders o JOIN users u ON o.user_id = u.user_id WHERE o.status='tasdiqlandi' GROUP BY o.user_id ORDER BY total_spent DESC LIMIT 10''')
            top_users = cursor.fetchall()
        
        top_text = ""
        medals = ["🥇", "🥈", "🥉", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣", "🔟"]
        if top_users:
            for idx, user in enumerate(top_users):
                name = (user[0] or "Foydalanuvchi")[:15]
                spent = user[1] or 0
                medal = medals[idx] if idx < 10 else f"{idx+1}."
                top_text += f"{medal} {name} — {spent:,.0f} so'm\n"
        else: top_text = "<i>Hozircha bu hafta xaridlar amalga oshirilmadi.</i>"
            
        text = (f"📊 <b>B O T  S T A T I S T I K A S I</b>\n━━━━━━━━━━━━━━━━━━━━\n"
                f"👥 <b>Jami foydalanuvchilar:</b> {total_users} ta\n"
                f"🛍 <b>Muvaffaqiyatli savdolar:</b> {count} ta\n"
                f"💸 <b>Jami savdo aylanmasi:</b> {total_volume:,.0f} so'm\n\n"
                f"🏆 <b>ENG YAXSHI XARIDORLAR (TOP-10):</b>\n\n"
                f"<blockquote>{top_text}</blockquote>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n⭐⭐⭐⭐⭐\nBot ishonchlilik darajasi: 100%")
        await call.message.edit_text(text, parse_mode="HTML", reply_markup=inline_cancel_only())
    except Exception as e:
        await call.answer("Statistikani yuklashda xatolik yuz berdi!", show_alert=True)

@dp.callback_query(F.data == "trader_rating")
async def trader_rating_handler(call: types.CallbackQuery):
    await statistika_handler(call) 

@dp.callback_query(F.data == "my_wallet")
async def my_wallet_handler(call: types.CallbackQuery):
    cursor.execute("SELECT balance_uzs, balance_usdt, balance_stars, balance_uc, user_card FROM users WHERE user_id=?", (call.from_user.id,))
    data = cursor.fetchone()
    uzs, usdt, stars, uc, card = data if data else (0, 0, 0, 0, "Karta qo'shilmagan")
    card = card if (card and card.strip() != "") else "Karta qo'shilmagan"
    
    text = (f"📊 <b>H I S O B I N G I Z</b>\n\n🔎 ID: <code>{call.from_user.id}</code>\n💳 Karta: <b>{card}</b>\n\n"
            f"💲 USDT: {usdt:.2f} $\n⭐️ Stars: {stars:,.0f} Stars\n🛡 UC: {uc} UC\n💵 Som: {uzs:,.0f} so'm\n\n"
            f"🎁 <b>Referal tizimi:</b>\nHar bir taklifingiz uchun <b>1 Stars</b> yoki <b>{get_setting('ref_usdt')} USDT</b> beriladi!\n\n"
            f"🔗 <b>USDT ishlash taklif havolasi:</b>\n👉 https://t.me/{BOT_USERNAME}?start={call.from_user.id}_usdt\n\n"
            f"🔗 <b>STARS ishlash taklif havolasi:</b>\n👉 https://t.me/{BOT_USERNAME}?start={call.from_user.id}_stars")
    
    try: await call.message.edit_text(text, parse_mode="HTML", reply_markup=wallet_menu(), disable_web_page_preview=True)
    except:
        await call.message.delete()
        await call.message.answer(text, parse_mode="HTML", reply_markup=wallet_menu(), disable_web_page_preview=True)

@dp.callback_query(F.data == "wallet_add_card")
async def add_card_start(call: types.CallbackQuery, state: FSMContext):
    await state.set_state(WalletState.adding_card)
    await call.message.edit_text("💳 Pulingizni yechib olish uchun karta raqamingizni kiriting:", reply_markup=inline_cancel_only())

@dp.message(WalletState.adding_card)
async def add_card_finish(message: types.Message, state: FSMContext):
    cursor.execute("UPDATE users SET user_card=? WHERE user_id=?", (message.text, message.from_user.id))
    conn.commit()
    msg = await message.answer("✅ Kartangiz saqlandi!")
    await asyncio.sleep(1.5)
    await msg.delete()
    await message.delete()
    await message.answer(main_menu_text(), reply_markup=main_inline_menu(), parse_mode="HTML", disable_web_page_preview=True)
    await state.clear()

# --- USDT ni UZS ga almashtirish ---
@dp.callback_query(F.data == "convert_usdt")
async def convert_usdt_handler(call: types.CallbackQuery):
    cursor.execute("SELECT balance_usdt FROM users WHERE user_id=?", (call.from_user.id,))
    usdt = cursor.fetchone()[0]
    if usdt < 1: return await call.answer("Buning uchun hisobingizda kamida 1 USDT bo'lishi kerak!", show_alert=True)
    
    usdt_buy_price = float(get_setting("usdt_buy_price"))
    uzs_amount = usdt * usdt_buy_price
    
    cursor.execute("UPDATE users SET balance_usdt = 0, balance_uzs = balance_uzs + ? WHERE user_id=?", (uzs_amount, call.from_user.id))
    conn.commit()
    await call.answer(f"✅ Muvaffaqiyatli!\n{usdt:.2f} USDT {uzs_amount:,.0f} so'mga almashtirildi.", show_alert=True)
    await my_wallet_handler(call) 

# --- Hisobni to'ldirish ---
@dp.callback_query(F.data == "wallet_deposit")
async def deposit_start(call: types.CallbackQuery, state: FSMContext):
    await state.set_state(WalletState.depositing_amount)
    await call.message.edit_text("📥 Qanchaga to'ldirmoqchisiz? Miqdorni so'mda yozing:", reply_markup=inline_cancel_only())

@dp.message(WalletState.depositing_amount)
async def deposit_amount(message: types.Message, state: FSMContext):
    if not message.text.isdigit(): return await message.answer("Faqat raqam kiriting!", reply_markup=inline_cancel_only())
    await state.update_data(amount=float(message.text))
    await state.set_state(WalletState.depositing_receipt)
    msg = f"💳 Karta raqami: <code>{get_setting('card_number')}</code>\n👤 Qabul qiluvchi: {get_setting('admin_name')}\n💵 To'lov summasi: <b>{float(message.text):,.0f} so'm</b>\n\nShu kartaga pul tashlang va rasmini yuboring."
    await message.answer(msg, parse_mode="HTML", reply_markup=inline_cancel_only())

@dp.message(WalletState.depositing_receipt, F.photo)
async def deposit_receipt(message: types.Message, state: FSMContext):
    data = await state.get_data()
    photo_id = message.photo[-1].file_id
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Tasdiqlash (Qo'shish)", callback_data=f"dep_appr_{message.from_user.id}_{data['amount']}")],
        [InlineKeyboardButton(text="❌ Rad etish", callback_data=f"dep_rej_{message.from_user.id}")]
    ])
    msg = f"📥 <b>HISOB TO'LDIRISH SO'ROVI</b>\n\n👤 Mijoz: {message.from_user.mention_html()}\n💵 Miqdor: {data['amount']:,.0f} so'm"
    try:
        await bot.send_photo(chat_id=int(ADMIN_ID), photo=photo_id, caption=msg, parse_mode="HTML", reply_markup=kb)
        m = await message.answer("✅ To'lov cheki adminga yuborildi.")
        await asyncio.sleep(2)
        await m.delete()
        await message.answer(main_menu_text(), reply_markup=main_inline_menu(), parse_mode="HTML", disable_web_page_preview=True)
    except: pass
    await state.clear()

@dp.callback_query(F.data.startswith("dep_appr_"))
async def deposit_approve(call: types.CallbackQuery):
    if str(call.from_user.id) != str(ADMIN_ID): return
    _, _, user_id, amount = call.data.split("_")
    cursor.execute("UPDATE users SET balance_uzs = balance_uzs + ? WHERE user_id=?", (float(amount), int(user_id)))
    conn.commit()
    await call.message.edit_caption(caption=call.message.caption + "\n\n✅ <b>TASDIQLANDI VA BALANSGA QO'SHILDI</b>", parse_mode="HTML", reply_markup=None)
    try: await bot.send_message(chat_id=int(user_id), text=f"🎉 Hisobingiz muvaffaqiyatli {float(amount):,.0f} so'mga to'ldirildi!")
    except: pass

@dp.callback_query(F.data.startswith("dep_rej_"))
async def deposit_reject(call: types.CallbackQuery):
    if str(call.from_user.id) != str(ADMIN_ID): return
    user_id = call.data.split("_")[2]
    await call.message.edit_caption(caption=call.message.caption + "\n\n❌ <b>RAD ETILDI</b>", parse_mode="HTML", reply_markup=None)
    try: await bot.send_message(chat_id=int(user_id), text="❌ Hisob to'ldirish rad etildi.")
    except: pass

# --- UZS yechib olish ---
@dp.callback_query(F.data == "wallet_withdraw")
async def withdraw_start(call: types.CallbackQuery, state: FSMContext):
    cursor.execute("SELECT balance_uzs, user_card FROM users WHERE user_id=?", (call.from_user.id,))
    bal, card = cursor.fetchone()
    if bal <= 0: return await call.answer("Hisobingizda mablag' yo'q!", show_alert=True)
    if card == "Karta qo'shilmagan" or card.strip() == "": return await call.answer("Iltimos, avval karta raqamingizni qo'shing!", show_alert=True)
    await state.update_data(max_bal=bal, card=card)
    await state.set_state(WalletState.withdrawing_amount)
    await call.message.edit_text(f"Mavjud balans: <b>{bal:,.0f} so'm</b>\n💳 Karta: {card}\n\nQancha yechmoqchisiz?", parse_mode="HTML", reply_markup=inline_cancel_only())

@dp.message(WalletState.withdrawing_amount)
async def withdraw_amount(message: types.Message, state: FSMContext):
    if not message.text.isdigit(): return await message.answer("Faqat raqam kiriting!", reply_markup=inline_cancel_only())
    amount = float(message.text)
    data = await state.get_data()
    if amount > data['max_bal']: return await message.answer("Kiritilgan summa balansingizdan ko'p!", reply_markup=inline_cancel_only())
    if amount < 15000: return await message.answer("Eng kam yechish summasi 15,000 so'm.", reply_markup=inline_cancel_only())
    
    cursor.execute("UPDATE users SET balance_uzs = balance_uzs - ? WHERE user_id=?", (amount, message.from_user.id))
    conn.commit()
    
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="✅ To'lab berildi (Skrinshot)", callback_data=f"withd_{message.from_user.id}_{amount}")]])
    msg = f"📤 <b>PUL YECHISH SO'ROVI</b>\n\n👤 Mijoz: {message.from_user.mention_html()}\n💵 Miqdor: {amount:,.0f} so'm\n💳 Karta: <code>{data['card']}</code>"
    
    try:
        await bot.send_message(chat_id=int(ADMIN_ID), text=msg, parse_mode="HTML", reply_markup=kb)
        m = await message.answer("✅ Yechish so'rovingiz adminga yuborildi.")
        await asyncio.sleep(2)
        await m.delete()
        await message.answer(main_menu_text(), reply_markup=main_inline_menu(), parse_mode="HTML", disable_web_page_preview=True)
    except: pass
    await state.clear()

@dp.callback_query(F.data.startswith("withd_"))
async def withdraw_done_start(call: types.CallbackQuery, state: FSMContext):
    if str(call.from_user.id) != str(ADMIN_ID): return
    _, user_id, amount = call.data.split("_")
    await state.update_data(with_user_id=user_id, with_amount=amount)
    await state.set_state(AdminState.sending_withdraw_proof)
    await call.message.delete()
    await call.message.answer(f"📸 <b>{float(amount):,.0f} so'm</b> mijoz kartasiga to'lab berilganligi haqida skrinshot yuboring.", parse_mode="HTML", reply_markup=inline_cancel_only())

@dp.message(AdminState.sending_withdraw_proof, F.photo)
async def withdraw_proof_received(message: types.Message, state: FSMContext):
    if str(message.from_user.id) != str(ADMIN_ID): return
    data = await state.get_data()
    user_id = data.get("with_user_id")
    amount = float(data.get("with_amount"))
    photo_id = message.photo[-1].file_id 
    
    cursor.execute("SELECT first_name, user_id FROM users WHERE user_id=?", (int(user_id),))
    u_data = cursor.fetchone()
    username = u_data[0] if u_data else "Foydalanuvchi"
    
    try: await bot.send_photo(chat_id=int(user_id), photo=photo_id, caption=f"🎉 <b>Pulingiz to'lab berildi!</b>\nSizning {amount:,.0f} so'm yechish so'rovingiz muvaffaqiyatli amalga oshirildi.", parse_mode="HTML")
    except: pass
    
    review_msg = (f"🎉 <b>MUVAFFAQIYATLI PUL YECHISH!</b> 🎉\n\n"
                  f"<blockquote>👤 <b>Mijoz:</b> <a href='tg://user?id={user_id}'>{username}</a>\n"
                  f"💳 <b>Summa:</b> {amount:,.0f} so'm\n"
                  f"⏱ <b>Vaqt:</b> {time.strftime('%H:%M | %d.%m.%Y')}</blockquote>\n\n"
                  f"✅ <i>Barcha to'lovlar ishonchli va tezkor!</i>")
    try: await bot.send_photo(chat_id=REVIEWS_CHANNEL, photo=photo_id, caption=review_msg, parse_mode="HTML", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🤖 Botga o'tish", url=f"t.me/{BOT_USERNAME}")]]))
    except: pass

    await message.answer("✅ Skrinshot mijozga va Otziv kanalga yuborildi!")
    await state.clear()

# --- Stars (GIFT) Yechib Olish Tizimi ---
@dp.callback_query(F.data == "withdraw_stars")
async def withdraw_stars_handler(call: types.CallbackQuery):
    cursor.execute("SELECT balance_stars FROM users WHERE user_id=?", (call.from_user.id,))
    stars = cursor.fetchone()[0]
    if stars < 15:
        return await call.answer("Buning uchun hisobingizda kamida 15 Stars bo'lishi kerak!", show_alert=True)
    
    kb = InlineKeyboardMarkup(inline_keyboard=[])
    options = [15, 25, 50, 75, 100, 250, 500, 1000]
    row = []
    for opt in options:
        if stars >= opt:
            row.append(InlineKeyboardButton(text=f"🎁 {opt} Stars", callback_data=f"req_stars_{opt}"))
            if len(row) == 2:
                kb.inline_keyboard.append(row)
                row = []
    if row: kb.inline_keyboard.append(row)
    kb.inline_keyboard.append([InlineKeyboardButton(text="⬅️ Orqaga", callback_data="cancel_action")])
    await call.message.edit_text("Qanday miqdordagi Stars (Gift) ni yechib olmoqchisiz?\nTanlang:", reply_markup=kb)

@dp.callback_query(F.data.startswith("req_stars_"))
async def req_stars_handler(call: types.CallbackQuery, state: FSMContext):
    amount = int(call.data.split("_")[2])
    await state.update_data(withdraw_stars_amount=amount)
    await state.set_state(WalletState.entering_gift_username)
    await call.message.edit_text(f"Siz {amount} Stars yechib olmoqchisiz.\n\nSovg'a qaysi profilga yuborilsin? Username ni @ bilan yozing:", reply_markup=inline_cancel_only())

@dp.message(WalletState.entering_gift_username)
async def finish_stars_withdraw(message: types.Message, state: FSMContext):
    data = await state.get_data()
    amount = data['withdraw_stars_amount']
    username = message.text
    
    cursor.execute("SELECT balance_stars FROM users WHERE user_id=?", (message.from_user.id,))
    bal = cursor.fetchone()[0]
    if bal < amount: return await message.answer("Xatolik! Balansingiz yetarli emas.", reply_markup=inline_cancel_only())
        
    cursor.execute("UPDATE users SET balance_stars = balance_stars - ? WHERE user_id=?", (amount, message.from_user.id))
    conn.commit()
    
    admin_msg = f"🎁 <b>STARS YECHISH SO'ROVI!</b>\n\n👤 Mijoz: {message.from_user.mention_html()}\n💎 Miqdor: {amount} Stars (Gift)\n🔗 Yuboriladigan profil: {username}"
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="✅ Yuborildi (Skrinshot)", callback_data=f"confirm_stars_{message.from_user.id}_{amount}")]])
    
    try:
        await bot.send_message(chat_id=int(ADMIN_ID), text=admin_msg, parse_mode="HTML", reply_markup=kb)
        m = await message.answer("✅ So'rovingiz adminga yuborildi.")
        await asyncio.sleep(2)
        await m.delete()
        await message.answer(main_menu_text(), reply_markup=main_inline_menu(), parse_mode="HTML", disable_web_page_preview=True)
    except: pass
    await state.clear()

@dp.callback_query(F.data.startswith("confirm_stars_"))
async def stars_withdraw_confirm_start(call: types.CallbackQuery, state: FSMContext):
    if str(call.from_user.id) != str(ADMIN_ID): return
    _, _, u_id, amt = call.data.split("_")
    await state.update_data(conf_stars_uid=u_id, conf_stars_amt=amt)
    await state.set_state(AdminState.sending_proof)
    await call.message.delete()
    await call.message.answer(f"📸 <b>{amt} Stars</b> yuborilgani haqida skrinshot yuboring:", parse_mode="HTML", reply_markup=inline_cancel_only())

# ========================================================
# P2P BO'LIMI
# ========================================================
@dp.callback_query(F.data == "p2p_market")
async def p2p_market_handler(call: types.CallbackQuery):
    if not check_working_hours():
        return await call.answer(OFFLINE_ALERT_MSG, show_alert=True)
    text = "⚖️ <b>P2P XAVFSIZ SAVDO BO'LIMI</b>\n\n🔹 <b>E'lon berish:</b> O'z narsangizni sotuvga qo'ying.\n🔹 <b>Kafil xizmati:</b> Bot orqali xavfsiz almashing!\n"
    await call.message.edit_text(text, parse_mode="HTML", reply_markup=p2p_market_menu())

@dp.callback_query(F.data == "p2p_rules")
async def p2p_rules_handler(call: types.CallbackQuery):
    fee = get_setting('p2p_fee_percent')
    text = f"📜 <b>P2P QOIDALARI:</b>\n1️⃣ Bot kafil sifatida o'rtada turadi.\n2️⃣ Xaridor pulni botga tashlaydi.\n3️⃣ Xaridor narsani olgach, bot pulni Sotuvchiga beradi.\n4️⃣ Kafil xizmati: <b>{fee}%</b>\n\nXavfsizlik 100% kafolatlangan! 🔐"
    await call.message.edit_text(text, parse_mode="HTML", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⬅️ Orqaga", callback_data="p2p_market")]]))

@dp.callback_query(F.data == "p2p_post_ad")
async def p2p_post_ad_handler(call: types.CallbackQuery, state: FSMContext):
    await call.message.edit_text("Nima sotmoqchisiz? Kategoriyani tanlang:", reply_markup=p2p_category_menu())

@dp.callback_query(F.data.startswith("p2p_cat_"))
async def p2p_ad_cat_chosen(call: types.CallbackQuery, state: FSMContext):
    cats = {"p2p_cat_user": "Username", "p2p_cat_channel": "Kanal/Guruh", "p2p_cat_game": "O'yin Akkaunti"}
    if call.data not in cats: return
    await state.update_data(category=cats[call.data])
    await state.set_state(P2PAdState.title)
    await call.message.edit_text("✍️ SOTILAYOTGAN NARSANING NOMI nima?", parse_mode="HTML", reply_markup=inline_cancel_only())

@dp.message(P2PAdState.title)
async def p2p_ad_title(message: types.Message, state: FSMContext):
    await state.update_data(title=message.text)
    await state.set_state(P2PAdState.price)
    await message.answer("💵 Sotish narxini so'mda yozing (Faqat raqam):", reply_markup=inline_cancel_only())

@dp.message(P2PAdState.price)
async def p2p_ad_price(message: types.Message, state: FSMContext):
    if not message.text.isdigit(): return await message.answer("Faqat raqamlarda yozing.", reply_markup=inline_cancel_only())
    await state.update_data(price=message.text)
    await state.set_state(P2PAdState.desc)
    await message.answer("📝 Batafsil ma'lumot yozing:", reply_markup=inline_cancel_only())

@dp.message(P2PAdState.desc)
async def p2p_ad_desc(message: types.Message, state: FSMContext):
    await state.update_data(desc=message.text)
    await state.set_state(P2PAdState.photo)
    await message.answer("🖼 Isbotlovchi rasm yuboring:", reply_markup=inline_cancel_only())

@dp.message(P2PAdState.photo, F.photo)
async def p2p_ad_photo(message: types.Message, state: FSMContext):
    data = await state.get_data()
    photo_id = message.photo[-1].file_id
    cursor.execute('''INSERT INTO p2p_ads (user_id, username, first_name, category, title, price, desc, photo_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?)''', 
                   (message.from_user.id, message.from_user.username, message.from_user.first_name, data['category'], data['title'], data['price'], data['desc'], photo_id))
    conn.commit()
    ad_id = cursor.lastrowid
    
    admin_msg = f"📝 <b>YANGI E'LON TUSHDI! (#AD_{ad_id})</b>\n\n👤 Sotuvchi: {message.from_user.mention_html()}\n📁 Kat: {data['category']}\n📌 Nom: {data['title']}\n💵 Narx: {int(data['price']):,.0f} so'm\nℹ️ Info: {data['desc']}"
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="✅ Kanalga chiqarish", callback_data=f"appr_ad_{ad_id}")], [InlineKeyboardButton(text="❌ Rad etish", callback_data=f"rej_ad_{ad_id}")]])
    try:
        await bot.send_photo(chat_id=int(ADMIN_ID), photo=photo_id, caption=admin_msg, parse_mode="HTML", reply_markup=kb)
        m = await message.answer("✅ E'loningiz adminga yuborildi.")
        await asyncio.sleep(2)
        await m.delete()
        await message.answer(main_menu_text(), reply_markup=main_inline_menu(), parse_mode="HTML", disable_web_page_preview=True)
    except: pass
    await state.clear()

@dp.callback_query(F.data.startswith("appr_ad_"))
async def approve_ad_action(call: types.CallbackQuery):
    if str(call.from_user.id) != str(ADMIN_ID): return
    ad_id = call.data.split("_")[2]
    cursor.execute("SELECT * FROM p2p_ads WHERE ad_id=?", (ad_id,))
    ad = cursor.fetchone()
    if ad:
        seller_contact = f"@{ad[2]}" if ad[2] else f"<a href='tg://user?id={ad[1]}'>{ad[3]}</a>"
        channel_post = f"🛍 <b>YANGI E'LON</b>\n\n📁 Kategoriya: {ad[4]}\n📌 Nomi: <b>{ad[5]}</b>\n💵 Narxi: {int(ad[6]):,.0f} so'm\nℹ️ Ma'lumot: {ad[7]}\n\n👤 Sotuvchi: {seller_contact}\n🛡 <i>Xavfsiz xarid qilish uchun @{BOT_USERNAME} kafilligidan foydalaning!</i>"
        try:
            await bot.send_photo(chat_id=P2P_CHANNEL, photo=ad[8], caption=channel_post, parse_mode="HTML")
            await call.message.edit_caption(caption=call.message.caption + "\n\n✅ <b>KANALGA CHIQARILDI!</b>", parse_mode="HTML", reply_markup=None)
            await bot.send_message(chat_id=ad[1], text="🎉 E'loningiz kanalga muvaffaqiyatli joylandi!")
        except Exception as e: await call.answer("Kanalga yuborishda xato!", show_alert=True)

@dp.callback_query(F.data.startswith("rej_ad_"))
async def reject_ad_action(call: types.CallbackQuery):
    if str(call.from_user.id) != str(ADMIN_ID): return
    ad_id = call.data.split("_")[2]
    cursor.execute("SELECT user_id FROM p2p_ads WHERE ad_id=?", (ad_id,))
    ad = cursor.fetchone()
    if ad:
        try: await bot.send_message(chat_id=ad[0], text="❌ E'loningiz admin tomonidan rad etildi.")
        except: pass
    await call.message.edit_caption(caption=call.message.caption + "\n\n❌ RAD ETILDI!", parse_mode="HTML", reply_markup=None)

@dp.callback_query(F.data == "p2p_escrow")
async def p2p_escrow_handler(call: types.CallbackQuery, state: FSMContext):
    await call.message.edit_text("Siz bu kelishuvda kimsiz?", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Sotuvchiman", callback_data="p2p_role_seller"), InlineKeyboardButton(text="Xaridorman", callback_data="p2p_role_buyer")], [InlineKeyboardButton(text="🚫 Bekor qilish", callback_data="cancel_action")]]))

@dp.callback_query(F.data.startswith("p2p_role_"))
async def p2p_escrow_role(call: types.CallbackQuery, state: FSMContext):
    role = "Sotuvchi" if call.data == "p2p_role_seller" else "Xaridor"
    await state.update_data(role=role)
    await state.set_state(P2PEscrowState.item_name)
    await call.message.edit_text(f"Siz <b>{role}siz</b>.\n\nOldi-sotdi qilinayotgan narsa nima?", parse_mode="HTML", reply_markup=inline_cancel_only())

@dp.message(P2PEscrowState.item_name)
async def p2p_escrow_item(message: types.Message, state: FSMContext):
    await state.update_data(item_name=message.text)
    await state.set_state(P2PEscrowState.price)
    await message.answer("Kelishilgan yakuniy narxni yozing (so'mda, faqat raqam):", reply_markup=inline_cancel_only())

@dp.message(P2PEscrowState.price)
async def p2p_escrow_price(message: types.Message, state: FSMContext):
    if not message.text.isdigit(): return await message.answer("Faqat raqam kiriting.", reply_markup=inline_cancel_only())
    price = float(message.text)
    fee = (price * float(get_setting('p2p_fee_percent'))) / 100
    await state.update_data(price=price, fee=fee)
    await state.set_state(P2PEscrowState.partner)
    await message.answer(f"Kelishilgan narx: <b>{price:,.0f} so'm</b>\nKafil xizmati: <b>{get_setting('p2p_fee_percent')}% ({fee:,.0f} so'm)</b>\n\nIkkinchi tomonning Username'sini @ bilan yozing:", parse_mode="HTML", reply_markup=inline_cancel_only())

@dp.message(P2PEscrowState.partner)
async def p2p_escrow_finish(message: types.Message, state: FSMContext):
    data = await state.get_data()
    contract = f"🤝 <b>YANGI KAFIL BITIMI!</b>\n\n👤 Murojaatchi ({data['role']}): {message.from_user.mention_html()}\n🤝 Ikkinchi tomon: {message.text}\n📌 Obyekt: {data['item_name']}\n💵 Narx: {data['price']:,.0f} so'm\n⚖️ Bot xizmat haqqi: {data['fee']:,.0f} so'm"
    try:
        await bot.send_message(chat_id=int(ADMIN_ID), text=contract, parse_mode="HTML")
        m = await message.answer("📜 <b>Xavfsiz bitim shartnomasi Adminga yuborildi!</b>", parse_mode="HTML")
        await asyncio.sleep(2)
        await m.delete()
        await message.answer(main_menu_text(), reply_markup=main_inline_menu(), parse_mode="HTML", disable_web_page_preview=True)
    except: pass
    await state.clear()

# ========================================================
# XARID QILISH (Faqat Ichki Hisob orqali - Stars)
# ========================================================
allowed_buy_actions = ["buy_asset_TON", "sell_asset_TON", "buy_asset_USDT", "sell_asset_USDT", "buy_menu_Stars", "buy_menu_Gift", "buy_menu_Premium", "buy_menu_Games", "buy_menu_Sub", "game_menu_uc", "game_menu_so2", "game_menu_ml"]

@dp.callback_query(F.data.in_(allowed_buy_actions) | F.data.startswith("game_menu_"))
async def purchase_router(call: types.CallbackQuery, state: FSMContext):
    action = call.data
    
    # 7:00 dan 22:00 gacha cheklov (Faqat STARS 24/7 ishlaydi)
    if action != "buy_menu_Stars" and ("stars" not in action):
        if not check_working_hours():
            return await call.answer(OFFLINE_ALERT_MSG, show_alert=True)
            
    if action == "buy_menu_Games":
        text = "🎮 <b>O'YINLARGA DONAT QILISH</b>\n\nQaysi o'yinga donat qilmoqchisiz?"
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔋 PUBG Mobile UC", callback_data="game_menu_uc")],
            [InlineKeyboardButton(text="🔫 Standoff 2", callback_data="game_menu_so2")],
            [InlineKeyboardButton(text="💎 Mobile Legends", callback_data="game_menu_ml")],
            [InlineKeyboardButton(text="⬅️ Orqaga", callback_data="cancel_action")]
        ])
        return await call.message.edit_text(text, parse_mode="HTML", reply_markup=kb)

    if action == "buy_menu_Sub":
        text = "🎬 <b>PREMIUM OBUNALAR VA GIFT KARTA</b>\n\nKerakli obunani tanlang:"
        return await call.message.edit_text(text, parse_mode="HTML", reply_markup=build_grid_keyboard(sub_packages, cols=1))

    if action.startswith("buy_asset_") or action.startswith("sell_asset_"):
        asset = action.split("_")[2]
        if "buy" in action:
            if asset == "TON":
                base_price = await get_ton_price()
                if not base_price: return await call.answer("Kursni bilib bo'lmadi.", show_alert=True)
                price = base_price + float(get_setting("ton_markup"))
            else: 
                base_price = await get_usdt_price()
                if not base_price: return await call.answer("Kursni bilib bo'lmadi.", show_alert=True)
                price = base_price + float(get_setting("usdt_markup"))
            asset_name = f"{asset} olish"
            txt = f"💎 1 {asset} = {price:,.0f} so'm\n\nQancha {asset} olmoqchisiz...✍️"
        else:
            if asset == "TON":
                base_price = await get_ton_price()
                if not base_price: return await call.answer("Kursni bilib bo'lmadi.", show_alert=True)
                price = base_price - float(get_setting("ton_markdown"))
            else: 
                base_price = await get_usdt_price()
                if not base_price: return await call.answer("Kursni bilib bo'lmadi.", show_alert=True)
                price = base_price - float(get_setting("usdt_markdown"))
            asset_name = f"{asset} sotish"
            txt = f"💎 1 {asset} = {price:,.0f} so'm (Biz oladigan narx)\n\nQancha {asset} sotmoqchisiz...✍️"

        await state.update_data(asset_name=asset_name, price=price)
        await state.set_state(OrderState.entering_amount)
        return await call.message.edit_text(txt, reply_markup=inline_cancel_only())
        
    elif action.startswith("buy_menu_"):
        menu = action.replace("buy_menu_", "")
        if menu == "Stars": await call.message.edit_text("⭐️ Stars miqdorini tanlang 👉", reply_markup=build_grid_keyboard(stars_packages))
        elif menu == "Premium": await call.message.edit_text("💎 Tarifni tanlang 👉", reply_markup=build_grid_keyboard(premium_packages, cols=1))
        elif menu == "Gift": await call.message.edit_text("💝 Gift tanlang 👉", reply_markup=build_grid_keyboard(gift_packages))
        
    elif action.startswith("game_menu_"):
        game = action.replace("game_menu_", "")
        if game == "uc": await call.message.edit_text("🔋 Qancha UC olasiz? Tanlang 👉", reply_markup=build_grid_keyboard(uc_packages))
        elif game == "so2": await call.message.edit_text("🔫 Qancha Gold olasiz? Tanlang 👉", reply_markup=build_grid_keyboard(standoff_packages))
        elif game == "ml": await call.message.edit_text("💎 Qancha Almos olasiz? Tanlang 👉", reply_markup=build_grid_keyboard(ml_packages))

@dp.callback_query(F.data.startswith("pkg_"))
async def package_handler(call: types.CallbackQuery, state: FSMContext):
    pkg = call.data.replace("pkg_", "")
    
    if "stars" not in pkg:
        if not check_working_hours():
            return await call.answer(OFFLINE_ALERT_MSG, show_alert=True)
            
    if pkg in uc_packages: item = uc_packages[pkg]; txt = f"🆔 PUBG ID raqamingizni kiriting:"
    elif pkg in stars_packages: item = stars_packages[pkg]; txt = f"👤 Useringizni @ bilan yozing:"
    elif pkg in premium_packages: item = premium_packages[pkg]; txt = f"👤 Premium kimga olinadi? (@ bilan):"
    elif pkg in gift_packages: item = gift_packages[pkg]; txt = f"👤 Gift kimga yuboriladi? (@ bilan):"
    elif pkg in standoff_packages: item = standoff_packages[pkg]; txt = f"🆔 Standoff 2 o'yinchisi ID raqamini kiriting:"
    elif pkg in ml_packages: item = ml_packages[pkg]; txt = f"🆔 Mobile Legends ID (va Zone ID) kiriting:\nMasalan: 12345678 (1234)"
    elif pkg in sub_packages: item = sub_packages[pkg]; txt = f"📧 Siz bilan bog'lanishimiz uchun Telegram useringizni yozing:"
    else: return
    
    await state.update_data(asset_name=item['name'], amount=1, total_price=item['price'])
    await state.set_state(OrderState.entering_wallet)
    await call.message.edit_text(f"Siz {item['name']} tanladingiz.\n{txt}", reply_markup=inline_cancel_only())

@dp.message(OrderState.entering_amount)
async def process_amount(message: types.Message, state: FSMContext):
    try:
        amount = float(message.text)
        data = await state.get_data()
        price = data['price']
        total = amount * price
        
        await state.update_data(amount=amount, total_price=total)
        await state.set_state(OrderState.entering_wallet)
        
        if "olish" in data['asset_name']: txt = f"⚠️ O'z {data['asset_name'].split()[0]} hamyon manzilingizni tashlang...✍️"
        else: txt = "💳 Pullarni qabul qilish uchun Karta raqamingizni kiriting...✍️"
        await message.answer(txt, reply_markup=inline_cancel_only())
    except: await message.answer("Faqat raqam kiriting.", reply_markup=inline_cancel_only())

@dp.message(OrderState.entering_wallet)
async def process_wallet_and_check_balance(message: types.Message, state: FSMContext):
    await state.update_data(wallet=message.text)
    data = await state.get_data()
    total = data['total_price']
    asset_name = data['asset_name']
    
    if "sotish" in asset_name:
        await state.set_state(OrderState.sending_receipt)
        bot_wall = get_setting('bot_ton_wallet') if "TON" in asset_name else get_setting('bot_usdt_wallet')
        msg = f"💎 Bizning manzilimiz: <code>{bot_wall}</code>\n\nShu manzilga <b>{data['amount']}</b> tashlang va skrinshot yuboring."
        await message.answer(msg, parse_mode="HTML", reply_markup=inline_cancel_only())
        return

    cursor.execute("SELECT balance_uzs FROM users WHERE user_id=?", (message.from_user.id,))
    bal = cursor.fetchone()[0]

    # FAQAT STARS xaridi uchun faqat Ichki Hisob orqali to'lov ishlaydi
    if "⭐️" in asset_name or "Stars" in asset_name:
        if bal < total:
            text = (f"❌ <b>Hisobingizda mablag' yetarli emas!</b>\n\n"
                    f"💳 Sizda bor: <b>{bal:,.0f} so'm</b>\n"
                    f"📉 Yana kerak: <b>{total - bal:,.0f} so'm</b>\n\n"
                    f"<i>Iltimos, hisobingizni to'ldirib qayta buyurtma bering.</i>")
            kb = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="📥 Hisob to'ldirish", callback_data="wallet_deposit")],
                [InlineKeyboardButton(text="⬅️ Bosh menyu", callback_data="cancel_action")]
            ])
            await message.answer(text, parse_mode="HTML", reply_markup=kb)
            await state.clear()
        else:
            text = (f"⭐️ Buyurtmangiz:\n"
                    f"👤 Username/Manzil: {data['wallet']}\n"
                    f"⭐️ Miqdor: {data.get('amount', 1)} {asset_name}\n"
                    f"💵 Narx: {total:,.0f} so'm\n\n"
                    f"Buyurtmani tasdiqlaysizmi?")
            kb = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="✅ Tasdiqlayman", callback_data="confirm_buy_internal")],
                [InlineKeyboardButton(text="❌ Bekor qilish", callback_data="cancel_action")]
            ])
            await message.answer(text, reply_markup=kb, parse_mode="HTML")
            await state.set_state(OrderState.confirming_order)
    else:
        # BOSHQA NARSALAR UCHUN TANLOV
        await state.set_state(OrderState.choosing_payment)
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="💳 Karta orqali to'lash", callback_data="pay_card")],
            [InlineKeyboardButton(text=f"💰 Ichki hisobdan to'lash ({bal:,.0f} so'm bor)", callback_data="pay_balance")],
            [InlineKeyboardButton(text="🚫 Bekor qilish", callback_data="cancel_action")]
        ])
        await message.answer(f"Jami to'lov: <b>{total:,.0f} so'm</b>\nTo'lov usulini tanlang:", parse_mode="HTML", reply_markup=kb)

@dp.callback_query(OrderState.confirming_order, F.data == "confirm_buy_internal")
async def confirm_buy_internal(call: types.CallbackQuery, state: FSMContext):
    data = await state.get_data()
    total = data['total_price']
    
    cursor.execute("SELECT balance_uzs FROM users WHERE user_id=?", (call.from_user.id,))
    bal = cursor.fetchone()[0]
    if bal < total: return await call.answer("❌ Hisobingizda yetarli mablag' yo'q!", show_alert=True)
    
    cursor.execute("UPDATE users SET balance_uzs = balance_uzs - ? WHERE user_id=?", (total, call.from_user.id))
    cursor.execute('''INSERT INTO orders (user_id, username, asset_name, amount, total_price, wallet, photo_id, status)
                      VALUES (?, ?, ?, ?, ?, ?, ?, 'kutilmoqda')''', 
                   (call.from_user.id, call.from_user.username, data['asset_name'], data.get('amount', 1), total, data['wallet'], 'BALANCE_PAID'))
    conn.commit()
    order_id = cursor.lastrowid
    
    admin_msg = f"🚨 <b>Yangi buyurtma! #ID_{order_id}</b>\n\n👤 Xaridor: {call.from_user.mention_html()}\n💎 Turi: <b>{data['asset_name']}</b>\n🔗 Manzil/User: <code>{data['wallet']}</code>\n✅ <b>TO'LOV QILINDI (HISOBIDAN YECHILDI: {total:,.0f} so'm)</b>\n👉 <i>Darhol mahsulotni tashlab bering va tasdiqlang!</i>"
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="✅ Tasdiqlash (Skrinshot yuborish)", callback_data=f"confirm_{order_id}")]])
    
    try:
        await bot.send_message(chat_id=int(ADMIN_ID), text=admin_msg, parse_mode="HTML", reply_markup=kb)
        await call.answer("✅ Buyurtmangiz qabul qilindi!", show_alert=True)
        await call.message.delete()
        await bot.send_message(call.from_user.id, main_menu_text(), reply_markup=main_inline_menu(), parse_mode="HTML", disable_web_page_preview=True)
    except: pass
    await state.clear()

@dp.callback_query(OrderState.choosing_payment)
async def process_payment_choice(call: types.CallbackQuery, state: FSMContext):
    data = await state.get_data()
    total = data['total_price']
    
    if call.data == "pay_card":
        await state.set_state(OrderState.sending_receipt)
        msg = f"💳 Karta: <code>{get_setting('card_number')}</code>\n👤 Ega: {get_setting('admin_name')}\n💵 Summa: <b>{total:,.0f} so'm</b>\n\nShu kartaga pul tashlab chekini yuboring."
        await call.message.edit_text(msg, parse_mode="HTML", reply_markup=inline_cancel_only())
        
    elif call.data == "pay_balance":
        cursor.execute("SELECT balance_uzs FROM users WHERE user_id=?", (call.from_user.id,))
        bal = cursor.fetchone()[0]
        if bal < total: return await call.answer("❌ Hisobingizda yetarli mablag' yo'q!", show_alert=True)
        
        cursor.execute("UPDATE users SET balance_uzs = balance_uzs - ? WHERE user_id=?", (total, call.from_user.id))
        cursor.execute('''INSERT INTO orders (user_id, username, asset_name, amount, total_price, wallet, photo_id, status)
                          VALUES (?, ?, ?, ?, ?, ?, ?, 'kutilmoqda')''', 
                       (call.from_user.id, call.from_user.username, data['asset_name'], data.get('amount', 1), total, data['wallet'], 'BALANCE_PAID'))
        conn.commit()
        order_id = cursor.lastrowid
        
        admin_msg = f"🚨 <b>Yangi buyurtma! #ID_{order_id}</b>\n\n👤 Xaridor: {call.from_user.mention_html()}\n💎 Turi: <b>{data['asset_name']}</b>\n🔗 Manzil: <code>{data['wallet']}</code>\n✅ <b>TO'LOV QILINDI (ICHKI HISOBDAN: {total:,.0f} so'm)</b>\n👉 <i>Darhol mahsulotni tashlab bering va tasdiqlang!</i>"
        kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="✅ Tasdiqlash (Skrinshot yuborish)", callback_data=f"confirm_{order_id}")]])
        try:
            await bot.send_message(chat_id=int(ADMIN_ID), text=admin_msg, parse_mode="HTML", reply_markup=kb)
            await call.answer("✅ To'lov ichki hisobingizdan yechildi! Buyurtmangiz tushadi.", show_alert=True)
            await call.message.delete()
            await bot.send_message(call.from_user.id, main_menu_text(), reply_markup=main_inline_menu(), parse_mode="HTML", disable_web_page_preview=True)
        except: pass
        await state.clear()

@dp.message(OrderState.sending_receipt, F.photo)
async def process_receipt(message: types.Message, state: FSMContext):
    data = await state.get_data()
    photo_id = message.photo[-1].file_id
    cursor.execute('''INSERT INTO orders (user_id, username, asset_name, amount, total_price, wallet, photo_id, status) VALUES (?, ?, ?, ?, ?, ?, ?, 'kutilmoqda')''', (message.from_user.id, message.from_user.username, data['asset_name'], data.get('amount', 1), data['total_price'], data['wallet'], photo_id))
    conn.commit()
    order_id = cursor.lastrowid
    
    admin_msg = f"🚨 <b>Yangi buyurtma (Karta)! #ID_{order_id}</b>\n\n👤 Xaridor: {message.from_user.mention_html()}\n💎 Turi: <b>{data['asset_name']}</b>\n🔗 Manzil/Karta: <code>{data['wallet']}</code>\n💵 Summa: {data['total_price']:,.0f} so'm\n"
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="✅ Tasdiqlash (Skrinshot)", callback_data=f"confirm_{order_id}")], [InlineKeyboardButton(text="❌ Bekor qilish", callback_data=f"reject_{order_id}")]])
    try:
        await bot.send_photo(chat_id=int(ADMIN_ID), photo=photo_id, caption=admin_msg, reply_markup=kb, parse_mode="HTML")
        m = await message.answer("✅ Buyurtmangiz adminga yuborildi.")
        await asyncio.sleep(2)
        await m.delete()
        await bot.send_message(message.from_user.id, main_menu_text(), reply_markup=main_inline_menu(), parse_mode="HTML", disable_web_page_preview=True)
        await state.clear()
    except: pass

@dp.message(OrderState.sending_receipt)
async def not_photo(message: types.Message):
    await message.answer("Iltimos, rasmni yuboring.", reply_markup=inline_cancel_only())

# --- TASDIQLASH VA OTZIVLAR ---
@dp.callback_query(F.data.startswith("confirm_"))
async def confirm_order_start(call: types.CallbackQuery, state: FSMContext):
    if str(call.from_user.id) != str(ADMIN_ID): return
    order_id = call.data.split("_")[1]
    await state.update_data(confirm_order_id=order_id)
    await state.set_state(AdminState.sending_proof)
    await call.message.delete()
    await call.message.answer(f"📸 <b>#ID_{order_id}</b> ni tasdiqlash uchun isbot (skrinshot) yuboring.\nBu mijozga va Otziv kanalga yuboriladi.", parse_mode="HTML", reply_markup=inline_cancel_only())

@dp.message(AdminState.sending_proof, F.photo)
async def admin_proof_received(message: types.Message, state: FSMContext):
    if str(message.from_user.id) != str(ADMIN_ID): return
    data = await state.get_data()
    order_id = data.get("confirm_order_id")
    admin_photo_id = message.photo[-1].file_id 
    
    cursor.execute("SELECT user_id, username, asset_name, amount, total_price FROM orders WHERE order_id=?", (order_id,))
    order = cursor.fetchone()
    if order:
        try: await bot.send_photo(chat_id=order[0], photo=admin_photo_id, caption=f"🎉 <b>Buyurtmangiz bajarildi!</b>\nSizning {order[3] if order[3] != 1 else ''} {order[2]} xaridingiz tasdiqlandi.", parse_mode="HTML")
        except: pass
        
        review_msg = (f"🎉 <b>YANGI MUVAFFAQIYATLI SAVDO!</b> 🎉\n\n"
                      f"<blockquote>👤 <b>Mijoz:</b> @{order[1]}\n"
                      f"📦 <b>Xarid:</b> {order[3] if order[3] != 1 else ''} {order[2]}\n"
                      f"💳 <b>Summa:</b> {order[4]:,.0f} so'm\n"
                      f"⏱ <b>Vaqt:</b> {time.strftime('%H:%M | %d.%m.%Y')}</blockquote>\n\n"
                      f"✅ <i>Barcha xaridlar ishonchli va tezkor kafolatlanadi!</i>")
        
        markup = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🤖 Botga o'tish", url=f"t.me/{BOT_USERNAME}")]])
        try: await bot.send_photo(chat_id=REVIEWS_CHANNEL, photo=admin_photo_id, caption=review_msg, parse_mode="HTML", reply_markup=markup)
        except: pass

        cursor.execute("UPDATE orders SET status='tasdiqlandi' WHERE order_id=?", (order_id,))
        conn.commit()
        await message.answer("✅ Tasdiqlandi va Otziv kanalga yuborildi!")
    await state.clear()

@dp.callback_query(F.data.startswith("reject_"))
async def reject_order(call: types.CallbackQuery):
    if str(call.from_user.id) != str(ADMIN_ID): return
    order_id = call.data.split("_")[1]
    cursor.execute("SELECT user_id, status, total_price FROM orders WHERE order_id=?", (order_id,))
    order = cursor.fetchone()
    if order:
        if order[1] == 'BALANCE_PAID': cursor.execute("UPDATE users SET balance_uzs = balance_uzs + ? WHERE user_id=?", (order[2], order[0]))
        cursor.execute("UPDATE orders SET status='bekor_qilindi' WHERE order_id=?", (order_id,))
        conn.commit()
        try: await bot.send_message(chat_id=order[0], text="❌ Buyurtma rad etildi. Pulingiz qaytarildi.")
        except: pass
        await call.message.edit_text(text=call.message.message.caption + "\n\n❌ RAD ETILDI.", parse_mode="HTML", reply_markup=None)

# --- ADMIN PANEL ---
def admin_menu():
    kb = [
        [InlineKeyboardButton(text="💵 USDT Sotish", callback_data="set_price_usdt_sell_price"), InlineKeyboardButton(text="💵 USDT Olish", callback_data="set_price_usdt_buy_price")],
        [InlineKeyboardButton(text="📈 TON Ustamasi (+)", callback_data="set_price_ton_markup"), InlineKeyboardButton(text="📉 TON Chegirmasi (-)", callback_data="set_price_ton_markdown")],
        [InlineKeyboardButton(text="💳 Karta (UZS)", callback_data="set_card"), InlineKeyboardButton(text="👤 Admin ismi", callback_data="set_admin_name")],
        [InlineKeyboardButton(text="📢 Xabar tarqatish", callback_data="broadcast")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=kb)

@dp.message(Command("admin"))
async def admin_command(message: types.Message):
    if str(message.from_user.id) == str(ADMIN_ID):
        await message.answer("👑 Admin panel", reply_markup=main_reply_menu())
        await message.answer("Tahrirlash uchun tanlang:", reply_markup=admin_menu())

@dp.callback_query(F.data.startswith("set_price_") | F.data.startswith("set_card") | F.data.startswith("set_admin_name") | F.data.startswith("set_wallet_"))
async def admin_settings_callback(call: types.CallbackQuery, state: FSMContext):
    if str(call.from_user.id) != str(ADMIN_ID): return
    key = call.data.replace("set_price_", "").replace("set_wallet_", "").replace("set_", "")
    await state.update_data(setting_key=key)
    prompts = {"usdt_sell_price": "💵 Mijozlarga USDT sotish narxini kiriting:","usdt_buy_price": "💵 Mijozlardan USDT sotib olish narxini kiriting:","ton_markup": "📈 TON sotishda birja kursiga qo'shiladigan ustama (so'm):","ton_markdown": "📉 Mijozdan TON olganda birja kursidan ayiriladigan summa (so'm):","card": "💳 Yangi UZS karta raqamini kiriting:","admin_name": "👤 Karta egasining ismini kiriting:"}
    await state.set_state(AdminState.setting_price_value)
    await call.message.edit_text(prompts.get(key, "Yangi qiymatni kiriting:"), reply_markup=inline_cancel_only())

@dp.message(AdminState.setting_price_value)
async def update_setting_value(message: types.Message, state: FSMContext):
    key = (await state.get_data())['setting_key']
    if key == "card": key = "card_number" 
    update_setting(key, message.text)
    m = await message.answer("✅ Muvaffaqiyatli yangilandi!")
    await asyncio.sleep(2)
    await m.delete()
    await message.delete()
    await message.answer("Admin Panel:", reply_markup=admin_menu())
    await state.clear()

@dp.callback_query(F.data == "broadcast")
async def broadcast_callback(call: types.CallbackQuery, state: FSMContext):
    await state.set_state(AdminState.broadcasting)
    await call.message.edit_text("Xabarni yuboring:", reply_markup=inline_cancel_only())

@dp.message(AdminState.broadcasting)
async def send_broadcast(message: types.Message, state: FSMContext):
    cursor.execute("SELECT user_id FROM users")
    users = cursor.fetchall()
    count = 0
    for user in users:
        try:
            await message.copy_to(chat_id=user[0])
            count += 1
            await asyncio.sleep(0.05) 
        except: pass
    await message.answer(f"✅ Xabar {count} ta foydalanuvchiga yuborildi.")
    await state.clear()

async def main():
    print("Bot ishga tushdi...")
    await bot.set_my_commands([types.BotCommand(command="start", description="Botni yangilash")])
    try: await bot.delete_webhook(drop_pending_updates=True) 
    except: pass
    try: await dp.start_polling(bot)
    except Exception as e: print(f"XATOLIK: {e}")

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, stream=sys.stdout)
    try: asyncio.run(main())
    except KeyboardInterrupt: print("Bot to'xtatildi")