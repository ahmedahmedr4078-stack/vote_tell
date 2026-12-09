import sqlite3
import asyncio
import os
import re
from dotenv import load_dotenv
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, KeyboardButton, Poll
from telegram.ext import ApplicationBuilder, ContextTypes, CommandHandler, MessageHandler, CallbackQueryHandler, filters

# 🔴 الإعدادات
load_dotenv()
TOKEN = os.getenv("TOKEN")
DB_PATH = "multi_quiz.db"

# --- قاعدة البيانات ---
def init_db():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.execute('CREATE TABLE IF NOT EXISTS linked_chats (chat_id TEXT PRIMARY KEY, title TEXT)')
    conn.commit()
    conn.close()

init_db()

# --- المحلل الذكي (المضبوط على ملفاتك) ---
def parse_multiple_quizzes(text):
    blocks = re.split(r'(?m)^\*\d+\.', text)
    all_quizzes = []
    for part in blocks[1:]:
        lines = [l.strip() for l in part.strip().split('\n') if l.strip()]
        if len(lines) < 3: continue
        q = lines[0]
        opts, c_idx, exp = [], 0, ""
        for line in lines[1:]:
            if line.startswith('#'): exp = line[1:].strip()
            elif line.startswith('+'):
                opt = line[1:].strip()
                if opt.endswith('='): 
                    c_idx = len(opts)
                    opt = opt[:-1].strip()
                opts.append(opt)
        if q and len(opts) >= 2: 
            all_quizzes.append({'q': q[:300], 'opts': opts[:10], 'c': c_idx, 'e': exp[:200]})
    return all_quizzes

# --- الدوال ---
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    kb = [[KeyboardButton("📝 إرسال بنك أسئلة")], [KeyboardButton("⚙️ إعدادات القنوات")]]
    await update.message.reply_text("مرحباً! أنا جاهز للنشر. استخدم الأزرار أدناه:", reply_markup=ReplyKeyboardMarkup(kb, resize_keyboard=True))

async def handle_msg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_data = context.user_data
    text = update.message.text
    
    # التعامل مع الملفات
    if update.message.document:
        file = await context.bot.get_file(update.message.document.file_id)
        content = (await file.download_as_bytearray()).decode('utf-8', errors='ignore')
        quizzes = parse_multiple_quizzes(content)
        if not quizzes: await update.message.reply_text("❌ لم أجد أسئلة بالتنسيق المطلوب."); return
        user_data['drafts'] = quizzes
        await update.message.reply_text(f"✅ تم التعرف على {len(quizzes)} سؤال. هل تريد النشر؟", 
                                       reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("نعم، اختر القنوات", callback_data="show_menu")]]))
        return

    if text == "📝 إرسال بنك أسئلة":
        await update.message.reply_text("أرسل ملف الـ txt الآن:")
    elif text == "⚙️ إعدادات القنوات":
        await show_channels(update, context)

async def show_channels(update, context, is_callback=False):
    conn = sqlite3.connect(DB_PATH)
    chats = conn.execute("SELECT chat_id, title FROM linked_chats").fetchall()
    conn.close()
    kb = [[InlineKeyboardButton(f"❌ {c[1]}", callback_data=f"rem_{c[0]}")] for c in chats]
    kb.append([InlineKeyboardButton("🔗 إضافة قناة", callback_data="add_new")])
    if is_callback: await update.callback_query.edit_message_text("⚙️ إدارة القنوات:", reply_markup=InlineKeyboardMarkup(kb))
    else: await update.message.reply_text("⚙️ إدارة القنوات:", reply_markup=InlineKeyboardMarkup(kb))

async def callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    data = query.data
    await query.answer()

    if data == "show_menu":
        conn = sqlite3.connect(DB_PATH)
        chats = conn.execute("SELECT chat_id, title FROM linked_chats").fetchall()
        conn.close()
        kb = [[InlineKeyboardButton(f"{c[1]}", callback_data=f"pub_{c[0]}")] for c in chats]
        kb.append([InlineKeyboardButton("📢 نشر في الكل", callback_data="pub_all")])
        await query.edit_message_text("🎯 اختر وجهة النشر:", reply_markup=InlineKeyboardMarkup(kb))
        
    elif data.startswith("pub_"):
        drafts = context.user_data.get('drafts', [])
        target = data.split('_')[1]
        conn = sqlite3.connect(DB_PATH)
        targets = [target] if target != "all" else [c[0] for c in conn.execute("SELECT chat_id FROM linked_chats").fetchall()]
        conn.close()
        
        await query.edit_message_text("⏳ جاري النشر...")
        for q in drafts:
            for tid in targets:
                try: 
                    await context.bot.send_poll(tid, q['q'], q['opts'], type=Poll.QUIZ, correct_option_id=q['c'], explanation=q['e'], is_anonymous=True)
                    await asyncio.sleep(1.2)
                except: continue
        await query.edit_message_text("✅ تم الانتهاء من النشر.")
        
    elif data == "add_new":
        context.user_data['state'] = 'linking'
        await query.edit_message_text("أرسل يوزر القناة (مثل @channel) أو الآيدي الآن:")
        
    elif data.startswith("rem_"):
        conn = sqlite3.connect(DB_PATH)
        conn.execute("DELETE FROM linked_chats WHERE chat_id=?", (data.split('_')[1],))
        conn.commit(); conn.close()
        await show_channels(update, context, True)

async def handle_link(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if context.user_data.get('state') == 'linking':
        try:
            chat = await context.bot.get_chat(update.message.text)
            conn = sqlite3.connect(DB_PATH)
            conn.execute("INSERT OR REPLACE INTO linked_chats VALUES (?, ?)", (str(chat.id), chat.title))
            conn.commit(); conn.close()
            await update.message.reply_text(f"✅ تم ربط: {chat.title}")
            context.user_data['state'] = None
        except Exception as e: await update.message.reply_text(f"❌ فشل: {e}")

if __name__ == '__main__':
    app = ApplicationBuilder().token(TOKEN).build()
    app.add_handler(CommandHandler('start', start))
    app.add_handler(CallbackQueryHandler(callback_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_link))
    app.add_handler(MessageHandler(filters.TEXT | filters.Document.ALL, handle_msg))
    print("🚀 البوت يعمل بنظام الأزرار!")
    app.run_polling()
