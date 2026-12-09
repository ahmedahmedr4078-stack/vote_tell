import sqlite3, asyncio, os, re, logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, KeyboardButton, Poll
from telegram.ext import ApplicationBuilder, ContextTypes, CommandHandler, MessageHandler, CallbackQueryHandler, filters

# 🔴 إعدادات البوت
TOKEN = os.getenv("TOKEN") 
DB_PATH = "bot_database.db"

logging.basicConfig(format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', level=logging.INFO)

# --- قاعدة بيانات احترافية ---
def get_db():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.execute('CREATE TABLE IF NOT EXISTS linked_chats (chat_id TEXT PRIMARY KEY, title TEXT)')
    conn.commit()
    return conn

# --- المحلل الذكي (النسخة الاحترافية) ---
def parse_quizzes(text):
    # تقطيع الأسئلة بأي تنسيق رقمي أو نجمي
    blocks = re.split(r'(?m)^\s*[\*١1]\.?\s+', text)
    quizzes = []
    letters = ['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I', 'J']
    for i, block in enumerate(blocks[1:], 1):
        lines = [l.strip() for l in block.split('\n') if l.strip()]
        if len(lines) < 3: continue
        q = f"{i}. {lines[0]}"[:300]
        opts, c_idx, exp = [], 0, ""
        for line in lines[1:]:
            if line.lower().startswith(('#', 'شرح', 'تفسير')): exp = f"{line[1:].strip()}"[:200]
            elif re.match(r'^[\+\-\*\•]', line):
                opt = re.sub(r'^[\+\-\*\•]\s*', '', line).strip()
                if opt.endswith(('=', '(صح)', '[صح]')): c_idx = len(opts); opt = re.sub(r'(=|\(صح\)|\[صح\])$', '', opt).strip()
                opts.append(f"{letters[len(opts)]}. {opt}"[:100])
        if q and len(opts) >= 2: quizzes.append({'q': q, 'opts': opts[:10], 'c': c_idx, 'e': exp})
    return quizzes

# --- الدوال الأساسية ---
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    kb = [[KeyboardButton("📝 إرسال بنك أسئلة"), KeyboardButton("🔗 ربط قناة")]]
    await update.message.reply_text("👋 <b>مرحباً بك في نظام النشر الذكي</b>\n\nاختر إجراءً من القائمة أدناه:", 
                                    reply_markup=ReplyKeyboardMarkup(kb, resize_keyboard=True), parse_mode="HTML")

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    if text == "📝 إرسال بنك أسئلة":
        await update.message.reply_text("📥 أرسل ملف الأسئلة (.txt) الآن:")
        context.user_data['state'] = 'waiting_file'
    elif text == "🔗 ربط قناة":
        context.user_data['state'] = 'linking'
        await update.message.reply_text("أرسل يوزر القناة (@channel) أو الآيدي الآن:")
    elif context.user_data.get('state') == 'linking':
        try:
            chat = await context.bot.get_chat(text)
            conn = get_db()
            conn.execute("INSERT OR REPLACE INTO linked_chats VALUES (?, ?)", (str(chat.id), chat.title))
            conn.commit()
            await update.message.reply_text(f"✅ تم ربط <b>{chat.title}</b> بنجاح!", parse_mode="HTML")
            context.user_data['state'] = None
        except Exception as e: await update.message.reply_text(f"❌ خطأ: {e}")

async def handle_docs(update: Update, context: ContextTypes.DEFAULT_TYPE):
    file = await context.bot.get_file(update.message.document.file_id)
    content = (await file.download_as_bytearray()).decode('utf-8', errors='ignore')
    quizzes = parse_quizzes(content)
    if not quizzes: await update.message.reply_text("⚠️ لم أجد أسئلة بالتنسيق المطلوب!"); return
    context.user_data['drafts'] = quizzes
    await update.message.reply_text(f"✅ تم تحليل <b>{len(quizzes)}</b> سؤال.\nهل تريد النشر؟", 
                                    reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🚀 نشر في الجميع", callback_data="pub_all")]]), parse_mode="HTML")

async def callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query; await query.answer()
    if query.data == "pub_all":
        drafts = context.user_data.get('drafts', [])
        targets = [c[0] for c in get_db().execute("SELECT chat_id FROM linked_chats").fetchall()]
        if not targets: await query.edit_message_text("❌ لا توجد قنوات مرتبطة!"); return
        await query.edit_message_text("⏳ جاري النشر...")
        for q in drafts:
            for tid in targets:
                try: 
                    await context.bot.send_poll(tid, q['q'], q['opts'], type=Poll.QUIZ, correct_option_id=q['c'], explanation=q['e'], is_anonymous=True)
                    await asyncio.sleep(1.8)
                except: continue
        await query.edit_message_text("✨ اكتمل النشر بنجاح!")

if __name__ == '__main__':
    app = ApplicationBuilder().token(TOKEN).build()
    app.add_handler(CommandHandler('start', start))
    app.add_handler(CallbackQueryHandler(callback_handler))
    app.add_handler(MessageHandler(filters.Document.ALL, handle_docs))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    print("🚀 البوت يعمل بنظام احترافي..")
    app.run_polling()
