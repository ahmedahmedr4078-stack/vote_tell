import sqlite3, asyncio, os, re, logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, KeyboardButton, Poll
from telegram.ext import ApplicationBuilder, ContextTypes, CommandHandler, MessageHandler, CallbackQueryHandler, filters

TOKEN = os.getenv("TOKEN")
DB_PATH = "multi_quiz.db"
logging.basicConfig(level=logging.INFO)

# --- قاعدة البيانات ---
def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute('CREATE TABLE IF NOT EXISTS linked_chats (chat_id TEXT PRIMARY KEY, title TEXT)')
init_db()

# --- المحلل الاحترافي مع الترقيم ---
def parse_quizzes(text):
    blocks = re.split(r'(?m)^\s*[\*١1]\.?\s+', text)
    quizzes = []
    letters = ['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I', 'J']
    for i, block in enumerate(blocks[1:], 1):
        lines = [l.strip() for l in block.split('\n') if l.strip()]
        if len(lines) < 3: continue
        q = f"{i}. {lines[0]}"[:300]
        opts, c_idx, exp = [], 0, ""
        for line in lines[1:]:
            if line.lower().startswith(('#', 'شرح', 'تفسير')): exp = line[1:].strip()[:200]
            elif re.match(r'^[\+\-\*\•]', line):
                opt = re.sub(r'^[\+\-\*\•]\s*', '', line).strip()
                if opt.endswith(('=', '(صح)', '[صح]')): c_idx = len(opts); opt = re.sub(r'(=|\(صح\)|\[صح\])$', '', opt).strip()
                opts.append(f"{letters[len(opts)]}. {opt}"[:100] if len(opts) < len(letters) else opt)
        if q and len(opts) >= 2: quizzes.append({'q': q, 'opts': opts[:10], 'c': c_idx, 'e': exp})
    return quizzes

# --- دالة النشر الذكي ---
async def publish_quizzes(update: Update, context: ContextTypes.DEFAULT_TYPE, target_id):
    query = update.callback_query
    drafts = context.user_data.get('drafts', [])
    targets = [target_id] if target_id != "all" else [c[0] for c in sqlite3.connect(DB_PATH).execute("SELECT chat_id FROM linked_chats").fetchall()]
    
    await query.edit_message_text(f"🚀 جاري النشر...")
    for quiz in drafts:
        for tid in targets:
            try:
                await context.bot.send_poll(tid, quiz['q'], quiz['opts'], type=Poll.QUIZ, correct_option_id=quiz['c'], explanation=quiz['e'], is_anonymous=True)
                await asyncio.sleep(1.8)
            except Exception as e: logging.error(f"Error: {e}")
    await query.edit_message_text(f"✅ تم الانتهاء من نشر {len(drafts)} سؤال مرقم.")

# --- دوال الإدارة والردود ---
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    kb = [[KeyboardButton("📝 إرسال بنك أسئلة"), KeyboardButton("⚙️ إدارة القنوات")]]
    await update.message.reply_text("مرحباً! أنا جاهز للنشر المرقم.", reply_markup=ReplyKeyboardMarkup(kb, resize_keyboard=True))

async def callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query; data = query.data; await query.answer()
    if data == "show_menu":
        chats = sqlite3.connect(DB_PATH).execute("SELECT chat_id, title FROM linked_chats").fetchall()
        kb = [[InlineKeyboardButton(f"📍 {c[1]}", callback_data=f"pub_{c[0]}")] for c in chats]
        kb.append([InlineKeyboardButton("📢 الكل", callback_data="pub_all")])
        await query.edit_message_text("🎯 اختر وجهة النشر:", reply_markup=InlineKeyboardMarkup(kb))
    elif data.startswith("pub_"): await publish_quizzes(update, context, data.split('_')[1] if data != "pub_all" else "all")

async def handle_incoming(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.message.text == "📝 إرسال بنك أسئلة":
        await update.message.reply_text("📥 أرسل الملف الآن.")
        context.user_data['state'] = 'waiting_file'
    elif update.message.document:
        content = (await (await context.bot.get_file(update.message.document.file_id)).download_as_bytearray()).decode('utf-8', errors='ignore')
        quizzes = parse_quizzes(content)
        if not quizzes: await update.message.reply_text("⚠️ تنسيق غير صحيح!"); return
        context.user_data['drafts'] = quizzes
        await update.message.reply_text(f"✅ تم التعرف على {len(quizzes)} سؤال مرقم.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🚀 نشر الآن", callback_data="show_menu")]]))

if __name__ == '__main__':
    app = ApplicationBuilder().token(TOKEN).build()
    app.add_handler(CommandHandler('start', start))
    app.add_handler(CallbackQueryHandler(callback_handler))
    app.add_handler(MessageHandler(filters.TEXT | filters.Document.ALL, handle_incoming))
    print("🚀 البوت يعمل الآن بنجاح!")
    app.run_polling()
