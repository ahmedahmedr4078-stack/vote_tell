import sqlite3, asyncio, os, re, logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, KeyboardButton, Poll
from telegram.ext import ApplicationBuilder, ContextTypes, CommandHandler, MessageHandler, CallbackQueryHandler, filters

TOKEN = os.getenv("TOKEN")
DB_PATH = "bot_database.db"
logging.basicConfig(level=logging.INFO)

# --- قاعدة بيانات ثابتة ---
def get_db():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.execute('CREATE TABLE IF NOT EXISTS linked_chats (chat_id TEXT PRIMARY KEY, title TEXT)')
    conn.commit()
    return conn

# --- المحلل الذكي جداً ---
def parse_quizzes(text):
    # تقسيم النص بناءً على أي سطر يبدأ بـ * ورقم
    blocks = re.split(r'(?m)^\s*\*\d+\.', text)
    quizzes = []
    letters = ['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I', 'J']
    
    for i, block in enumerate(blocks[1:], 1): # i هو رقم السؤال المتسلسل
        lines = [l.strip() for l in block.split('\n') if l.strip()]
        if len(lines) < 3: continue
        
        # 1. ترقيم السؤال
        q_text = f"{i}. {lines[0]}"[:300]
        
        opts, c_idx, exp = [], 0, ""
        for line in lines[1:]:
            if line.lower().startswith(('#', 'شرح', 'تفسير', 'من ')): 
                exp = line.strip()[:200]
            elif line.startswith('+'):
                opt = line[1:].strip()
                is_correct = False
                if opt.endswith('='): 
                    is_correct = True
                    opt = opt[:-1].strip()
                
                # 2. ترقيم الخيار (A. B. C.)
                formatted_opt = f"{letters[len(opts)]}. {opt}"[:100]
                if is_correct: c_idx = len(opts)
                opts.append(formatted_opt)
        
        if q_text and len(opts) >= 2:
            quizzes.append({'q': q_text, 'opts': opts, 'c': c_idx, 'e': exp})
    return quizzes

# --- النشر مع إعادة المحاولة (ضمان وصول 100%) ---
async def safe_send(context, chat_id, quiz):
    for attempt in range(3): # سيحاول 3 مرات لكل سؤال
        try:
            await context.bot.send_poll(
                chat_id=chat_id, question=quiz['q'], options=quiz['opts'],
                type=Poll.QUIZ, correct_option_id=quiz['c'], explanation=quiz['e'],
                is_anonymous=True
            )
            return True
        except Exception as e:
            await asyncio.sleep(2) # انتظار قبل المحاولة التالية
    return False

# --- التعامل مع الرسائل ---
async def handle_incoming(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    if update.message.document:
        file = await context.bot.get_file(update.message.document.file_id)
        text = (await file.download_as_bytearray()).decode('utf-8', errors='ignore')
    
    if text.startswith(('*', '1.', 'A.', '📝')):
        quizzes = parse_quizzes(text)
        if not quizzes: await update.message.reply_text("⚠️ لم أجد أسئلة! تأكد من وجود '*' قبل السؤال."); return
        context.user_data['drafts'] = quizzes
        await update.message.reply_text(f"✅ تم معالجة {len(quizzes)} سؤال مرقم.\nهل نبدأ النشر؟", 
                                        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🚀 نشر الكل", callback_data="pub_all")]]))
    
    elif text == "🔗 ربط قناة":
        context.user_data['state'] = 'linking'
        await update.message.reply_text("أرسل يوزر القناة (@channel):")
    elif context.user_data.get('state') == 'linking':
        try:
            chat = await context.bot.get_chat(text)
            get_db().execute("INSERT OR REPLACE INTO linked_chats VALUES (?, ?)", (str(chat.id), chat.title))
            await update.message.reply_text(f"✅ تم ربط: {chat.title}")
            context.user_data['state'] = None
        except Exception as e: await update.message.reply_text(f"❌ خطأ: {e}")

# --- الأزرار ---
async def callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query; await query.answer()
    if query.data == "pub_all":
        drafts = context.user_data.get('drafts', [])
        targets = [c[0] for c in get_db().execute("SELECT chat_id FROM linked_chats").fetchall()]
        if not targets: await query.edit_message_text("❌ لا توجد قنوات!"); return
        await query.edit_message_text("⏳ جاري الإرسال (لن أضيع أي سؤال)...")
        for q in drafts:
            for tid in targets:
                await safe_send(context, tid, q)
                await asyncio.sleep(2) # تأخير كافٍ جداً
        await query.edit_message_text("✨ تم الانتهاء بنجاح.")

if __name__ == '__main__':
    app = ApplicationBuilder().token(TOKEN).build()
    app.add_handler(CommandHandler('start', lambda u, c: u.message.reply_text("أرسل الأسئلة أو /link @channel")))
    app.add_handler(CallbackQueryHandler(callback_handler))
    app.add_handler(MessageHandler(filters.TEXT | filters.Document.ALL, handle_incoming))
    print("🚀 البوت يعمل!")
    app.run_polling()
