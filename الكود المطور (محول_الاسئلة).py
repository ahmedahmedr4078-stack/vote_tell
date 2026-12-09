import sqlite3, asyncio, os, re, logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, KeyboardButton, Poll
from telegram.ext import ApplicationBuilder, ContextTypes, CommandHandler, MessageHandler, CallbackQueryHandler, filters

TOKEN = os.getenv("TOKEN")
DB_PATH = "bot_database.db"
logging.basicConfig(level=logging.INFO)

def get_db():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.execute('CREATE TABLE IF NOT EXISTS linked_chats (chat_id TEXT PRIMARY KEY, title TEXT)')
    return conn

# --- المحلل الأكثر مرونة (يقبل أي تنسيق) ---
def parse_quizzes(text):
    # يبحث عن بداية أي سؤال (نجمة + رقم + نقطة + مسافات اختيارية)
    blocks = re.split(r'(?m)^\s*\*\d+\.\s*', text)
    quizzes = []
    letters = ['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I', 'J']
    
    for block in blocks[1:]:
        lines = [l.strip() for l in block.split('\n') if l.strip()]
        if len(lines) < 3: continue
        
        q = lines[0][:300]
        opts, c_idx, exp = [], 0, ""
        
        for line in lines[1:]:
            # الشرح
            if line.lower().startswith(('#', 'شرح', 'تفسير', 'من ')): 
                exp = line.strip()[:200]
            # الخيارات
            elif line.startswith('+'):
                opt = line[1:].strip()
                if opt.endswith('='): 
                    c_idx = len(opts)
                    opt = opt[:-1].strip()
                opts.append(f"{letters[len(opts)]}. {opt}"[:100] if len(opts) < len(letters) else opt)
        
        if q and len(opts) >= 2:
            quizzes.append({'q': q, 'opts': opts[:10], 'c': c_idx, 'e': exp})
    return quizzes

# --- الدوال الأساسية ---
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    kb = [[KeyboardButton("📝 إرسال بنك أسئلة"), KeyboardButton("🔗 ربط قناة")]]
    await update.message.reply_text("👋 البوت جاهز. أرسل الأسئلة (نص أو ملف .txt):", reply_markup=ReplyKeyboardMarkup(kb, resize_keyboard=True))

async def handle_incoming(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    content = ""
    
    if update.message.document:
        file = await context.bot.get_file(update.message.document.file_id)
        content = (await file.download_as_bytearray()).decode('utf-8', errors='ignore')
    elif text and text != "📝 إرسال بنك أسئلة" and text != "🔗 ربط قناة" and context.user_data.get('state') != 'linking':
        content = text
    
    # معالجة الربط
    if context.user_data.get('state') == 'linking':
        try:
            chat = await context.bot.get_chat(text)
            conn = get_db()
            conn.execute("INSERT OR REPLACE INTO linked_chats VALUES (?, ?)", (str(chat.id), chat.title))
            conn.commit()
            await update.message.reply_text(f"✅ تم ربط: {chat.title}")
            context.user_data['state'] = None
        except Exception as e: await update.message.reply_text(f"❌ خطأ: {e}")
        return

    if text == "📝 إرسال بنك أسئلة":
        await update.message.reply_text("📥 أرسل الأسئلة (نص أو ملف txt):")
    elif text == "🔗 ربط قناة":
        context.user_data['state'] = 'linking'
        await update.message.reply_text("أرسل يوزر القناة (@channel):")
    elif content:
        quizzes = parse_quizzes(content)
        if not quizzes: await update.message.reply_text("⚠️ لم أجد أسئلة! تأكد أن السؤال يبدأ بـ *1."); return
        context.user_data['drafts'] = quizzes
        await update.message.reply_text(f"✅ تم التعرف على {len(quizzes)} سؤال.\nنشر الكل؟", 
                                        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🚀 نشر في الجميع", callback_data="pub_all")]]))

async def callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query; await query.answer()
    if query.data == "pub_all":
        drafts = context.user_data.get('drafts', [])
        targets = [c[0] for c in get_db().execute("SELECT chat_id FROM linked_chats").fetchall()]
        if not targets: await query.edit_message_text("❌ لا توجد قنوات!"); return
        await query.edit_message_text("⏳ جاري النشر...")
        for q in drafts:
            for tid in targets:
                try: 
                    await context.bot.send_poll(tid, q['q'], q['opts'], type=Poll.QUIZ, correct_option_id=q['c'], explanation=q['e'], is_anonymous=True)
                    await asyncio.sleep(1.5)
                except: continue
        await query.edit_message_text("✨ تم النشر بنجاح!")

if __name__ == '__main__':
    app = ApplicationBuilder().token(TOKEN).build()
    app.add_handler(CommandHandler('start', start))
    app.add_handler(CallbackQueryHandler(callback_handler))
    app.add_handler(MessageHandler(filters.TEXT | filters.Document.ALL, handle_incoming))
    app.run_polling()
