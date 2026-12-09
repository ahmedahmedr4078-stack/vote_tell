import sqlite3, asyncio, os, re, logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, KeyboardButton, Poll
from telegram.ext import ApplicationBuilder, ContextTypes, CommandHandler, MessageHandler, CallbackQueryHandler, filters

TOKEN = os.getenv("TOKEN")
# قمت بتثبيت قاعدة البيانات في ملف واحد
DB_PATH = "multi_quiz.db"

# --- قاعدة البيانات (لا تلمسها) ---
def db_query(query, params=(), fetch=False):
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    c = conn.cursor()
    c.execute(query, params)
    res = c.fetchall() if fetch else None
    conn.commit()
    conn.close()
    return res

# --- المحلل (النسخة اللي بتعرف تقرأ ملفك + بتضيف ترقيم) ---
def parse_quizzes(text):
    # التقسيم بناءً على *1. *2.
    blocks = re.split(r'(?m)^\*\d+\.', text)
    quizzes = []
    letters = ['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I', 'J']
    
    for i, block in enumerate(blocks[1:], 1):
        lines = [l.strip() for l in block.split('\n') if l.strip()]
        if len(lines) < 3: continue
        
        # إضافة ترقيم للسؤال
        q = f"{i}. {lines[0]}"[:300]
        opts, c_idx, exp = [], 0, ""
        
        for line in lines[1:]:
            if line.startswith('#'): exp = line[1:].strip()
            elif line.startswith('+'):
                opt = line[1:].strip()
                if opt.endswith('='): 
                    c_idx = len(opts)
                    opt = opt[:-1].strip()
                # إضافة ترقيم A. B. C.
                opts.append(f"{letters[len(opts)]}. {opt}"[:100])
        
        if q and len(opts) >= 2: 
            quizzes.append({'q': q, 'opts': opts[:10], 'c': c_idx, 'e': exp[:200]})
    return quizzes

# --- الدوال الأساسية (التي لا تلمس الربط) ---
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    kb = [[KeyboardButton("📝 إرسال بنك أسئلة")], [KeyboardButton("⚙️ إعدادات القنوات")]]
    await update.message.reply_text("البوت جاهز.", reply_markup=ReplyKeyboardMarkup(kb, resize_keyboard=True))

async def handle_msg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    if text == "📝 إرسال بنك أسئلة":
        await update.message.reply_text("أرسل الملف:")
        context.user_data['state'] = 'wait_file'
    elif text == "⚙️ إعدادات القنوات":
        chats = db_query("SELECT chat_id, title FROM linked_chats", fetch=True)
        kb = [[InlineKeyboardButton(f"❌ {c[1]}", callback_data=f"rem_{c[0]}")] for c in chats]
        kb.append([InlineKeyboardButton("🔗 ربط جديد", callback_data='add_new')])
        await update.message.reply_text("إدارة:", reply_markup=InlineKeyboardMarkup(kb))
    elif context.user_data.get('state') == 'wait_file' and update.message.document:
        file = await context.bot.get_file(update.message.document.file_id)
        content = (await file.download_as_bytearray()).decode('utf-8', errors='ignore')
        quizzes = parse_quizzes(content)
        context.user_data['drafts'] = quizzes
        await update.message.reply_text(f"تم التعرف على {len(quizzes)} سؤال. النشر؟", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("نعم", callback_data="pub_all")]]))
        context.user_data['state'] = None
    elif context.user_data.get('state') == 'link_chat':
        try:
            chat = await context.bot.get_chat(text)
            db_query("INSERT OR REPLACE INTO linked_chats VALUES (?, ?)", (str(chat.id), chat.title))
            await update.message.reply_text(f"✅ ربط: {chat.title}")
            context.user_data['state'] = None
        except: await update.message.reply_text("❌ خطأ.")

async def callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query; await query.answer()
    if query.data == "pub_all":
        drafts = context.user_data.get('drafts', [])
        targets = [c[0] for c in db_query("SELECT chat_id FROM linked_chats", fetch=True)]
        await query.edit_message_text("⏳ جاري الإرسال...")
        for q in drafts:
            for tid in targets:
                try: 
                    await context.bot.send_poll(tid, q['q'], q['opts'], type=Poll.QUIZ, correct_option_id=q['c'], explanation=q['e'], is_anonymous=True)
                    await asyncio.sleep(1.8) # تأخير لضمان عدم الضياع
                except Exception as e: logging.error(f"Err: {e}")
        await query.edit_message_text("✅ تم.")
    elif query.data == 'add_new': context.user_data['state'] = 'link_chat'; await query.edit_message_text("أرسل اليوزر أو الآيدي:")
    elif query.data.startswith('rem_'): 
        db_query("DELETE FROM linked_chats WHERE chat_id=?", (query.data.split('_')[1],))
        await query.edit_message_text("✅ تم الحذف.")

if __name__ == '__main__':
    app = ApplicationBuilder().token(TOKEN).build()
    app.add_handler(CommandHandler('start', start))
    app.add_handler(CallbackQueryHandler(callback_handler))
    app.add_handler(MessageHandler(filters.TEXT | filters.Document.ALL, handle_msg))
    app.run_polling()
