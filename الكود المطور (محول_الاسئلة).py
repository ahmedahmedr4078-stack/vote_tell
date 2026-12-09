import sqlite3, asyncio, os, re, logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, KeyboardButton, Poll
from telegram.ext import ApplicationBuilder, ContextTypes, CommandHandler, MessageHandler, CallbackQueryHandler, filters

TOKEN = os.getenv("TOKEN")
DB_PATH = "bot_database.db"
logging.basicConfig(level=logging.INFO)

# --- قاعدة بيانات آمنة ---
def get_db():
    # isolation_level=None يمنع قفل القاعدة
    conn = sqlite3.connect(DB_PATH, check_same_thread=False, isolation_level=None)
    conn.execute('CREATE TABLE IF NOT EXISTS linked_chats (chat_id TEXT PRIMARY KEY, title TEXT)')
    return conn

# --- المحلل الاحترافي ---
def parse_quizzes(text):
    # يبحث عن بداية السؤال (نجمة متبوعة برقم ونقطة)
    blocks = re.split(r'(?m)^\s*\*\d+\.', text)
    quizzes = []
    letters = ['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I', 'J']
    for i, block in enumerate(blocks[1:], 1):
        lines = [l.strip() for l in block.split('\n') if l.strip()]
        if len(lines) < 3: continue
        q = f"{i}. {lines[0]}"[:300]
        opts, c_idx, exp = [], 0, ""
        for line in lines[1:]:
            if line.lower().startswith(('#', 'شرح', 'تفسير')): exp = line.strip()[:200]
            elif line.startswith('+'):
                opt = line[1:].strip()
                if opt.endswith('='): c_idx = len(opts); opt = opt[:-1].strip()
                opts.append(f"{letters[len(opts)]}. {opt}"[:100])
        if q and len(opts) >= 2: quizzes.append({'q': q, 'opts': opts[:10], 'c': c_idx, 'e': exp})
    return quizzes

# --- الدوال الأساسية ---
async def start(update, context):
    kb = [[KeyboardButton("📝 إرسال بنك أسئلة"), KeyboardButton("⚙️ إدارة القنوات")]]
    await update.message.reply_text("البوت جاهز.", reply_markup=ReplyKeyboardMarkup(kb, resize_keyboard=True))

async def handle_msg(update, context):
    text = update.message.text
    if text == "📝 إرسال بنك أسئلة":
        context.user_data['state'] = 'wait_file'
        await update.message.reply_text("أرسل ملف الـ txt:")
    elif text == "⚙️ إدارة القنوات":
        db = get_db()
        chats = db.execute("SELECT chat_id, title FROM linked_chats").fetchall()
        kb = [[InlineKeyboardButton(f"❌ {c[1]}", callback_data=f"rem_{c[0]}")] for c in chats]
        kb.append([InlineKeyboardButton("🔗 ربط جديد", callback_data='add_new')])
        await update.message.reply_text("إدارة القنوات:", reply_markup=InlineKeyboardMarkup(kb))
    elif update.message.document and context.user_data.get('state') == 'wait_file':
        file = await context.bot.get_file(update.message.document.file_id)
        content = (await file.download_as_bytearray()).decode('utf-8', errors='ignore')
        quizzes = parse_quizzes(content)
        context.user_data['drafts'] = quizzes
        await update.message.reply_text(f"تم تحليل {len(quizzes)} سؤال. هل تريد النشر؟", 
                                       reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🚀 نشر", callback_data="pub_all")]]))
        context.user_data['state'] = None
    elif context.user_data.get('state') == 'linking':
        try:
            chat = await context.bot.get_chat(text)
            get_db().execute("INSERT OR REPLACE INTO linked_chats VALUES (?, ?)", (str(chat.id), chat.title))
            await update.message.reply_text(f"✅ تم ربط: {chat.title}")
            context.user_data['state'] = None
        except Exception as e: await update.message.reply_text(f"❌ خطأ: {e}")

async def callback_handler(update, context):
    query = update.callback_query; await query.answer()
    if query.data == "pub_all":
        drafts = context.user_data.get('drafts', [])
        targets = [c[0] for c in get_db().execute("SELECT chat_id FROM linked_chats").fetchall()]
        await query.edit_message_text("⏳ جاري النشر...")
        for q in drafts:
            for tid in targets:
                try: 
                    await context.bot.send_poll(tid, q['q'], q['opts'], type=Poll.QUIZ, correct_option_id=q['c'], explanation=q['e'], is_anonymous=True)
                    await asyncio.sleep(2.0)
                except: continue
        await query.edit_message_text("✅ تم الانتهاء.")
    elif query.data == 'add_new': context.user_data['state'] = 'linking'; await query.edit_message_text("أرسل اليوزر أو الآيدي:")
    elif query.data.startswith('rem_'): 
        get_db().execute("DELETE FROM linked_chats WHERE chat_id=?", (query.data.split('_')[1],))
        await query.edit_message_text("✅ تم.")

if __name__ == '__main__':
    app = ApplicationBuilder().token(TOKEN).build()
    app.add_handler(CommandHandler('start', start))
    app.add_handler(CallbackQueryHandler(callback_handler))
    app.add_handler(MessageHandler(filters.TEXT | filters.Document.ALL, handle_msg))
    app.run_polling()
