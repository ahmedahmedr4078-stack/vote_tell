import sqlite3, asyncio, os, re, logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, KeyboardButton, Poll
from telegram.ext import ApplicationBuilder, ContextTypes, CommandHandler, MessageHandler, CallbackQueryHandler, filters

TOKEN = os.getenv("TOKEN")
DB_PATH = "bot_database.db"
# تفعيل سجل الأخطاء بشكل واضح
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

def get_db():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.execute('CREATE TABLE IF NOT EXISTS linked_chats (chat_id TEXT PRIMARY KEY, title TEXT)')
    conn.commit()
    return conn

def parse_quizzes(text):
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
                is_correct = False
                if opt.endswith('='): is_correct = True; opt = opt[:-1].strip()
                if is_correct: c_idx = len(opts)
                opts.append(f"{letters[len(opts)]}. {opt}"[:100])
        if q and len(opts) >= 2: quizzes.append({'q': q, 'opts': opts[:10], 'c': c_idx, 'e': exp})
    return quizzes

async def publish_task(context, drafts, targets, user_chat_id):
    success_count = 0
    total_expected = len(drafts) * len(targets)
    
    for q in drafts:
        for tid in targets:
            try:
                await context.bot.send_poll(tid, q['q'], q['opts'], type=Poll.QUIZ, 
                                            correct_option_id=q['c'], explanation=q['e'], is_anonymous=True)
                success_count += 1
                await asyncio.sleep(2)
            except Exception as e:
                logging.error(f"❌ فشل إرسال سؤال إلى {tid}: {e}")
                # إرسال تنبيه في الشات لو فشل
                await context.bot.send_message(chat_id=user_chat_id, text=f"⚠️ فشل إرسال سؤال للقناة {tid}: {e}")
    
    await context.bot.send_message(chat_id=user_chat_id, text=f"✨ انتهت المهمة! تم إرسال {success_count} من {total_expected} استطلاع.")

# --- الأزرار الأساسية ---
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    kb = [[KeyboardButton("📝 إرسال بنك أسئلة"), KeyboardButton("⚙️ إدارة القنوات")]]
    await update.message.reply_text("مرحباً بك. البوت جاهز.", reply_markup=ReplyKeyboardMarkup(kb, resize_keyboard=True))

async def handle_msg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    if text == "📝 إرسال بنك أسئلة":
        await update.message.reply_text("📥 أرسل الملف:")
        context.user_data['state'] = 'wait_file'
    elif text == "⚙️ إدارة القنوات":
        chats = get_db().execute("SELECT chat_id, title FROM linked_chats").fetchall()
        kb = [[InlineKeyboardButton(f"❌ {c[1]}", callback_data=f"rem_{c[0]}")] for c in chats]
        kb.append([InlineKeyboardButton("🔗 ربط جديد", callback_data='add_new')])
        await update.message.reply_text("إدارة:", reply_markup=InlineKeyboardMarkup(kb))
    elif context.user_data.get('state') == 'wait_file' and update.message.document:
        file = await context.bot.get_file(update.message.document.file_id)
        content = (await file.download_as_bytearray()).decode('utf-8', errors='ignore')
        drafts = parse_quizzes(content)
        context.user_data['drafts'] = drafts
        await update.message.reply_text(f"✅ تم التعرف على {len(drafts)} سؤال.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🚀 نشر الكل", callback_data="pub_all")]]))
        context.user_data['state'] = None
    elif context.user_data.get('state') == 'linking':
        chat = await context.bot.get_chat(text)
        get_db().execute("INSERT OR REPLACE INTO linked_chats VALUES (?, ?)", (str(chat.id), chat.title))
        await update.message.reply_text(f"✅ ربطت: {chat.title}")
        context.user_data['state'] = None

async def callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query; await query.answer()
    if query.data == "pub_all":
        drafts = context.user_data.get('drafts', [])
        targets = [c[0] for c in get_db().execute("SELECT chat_id FROM linked_chats").fetchall()]
        if not targets: await query.edit_message_text("❌ القائمة فارغة!"); return
        await query.edit_message_text("🚀 بدأت المهمة.. تابع الشات سيصلك تقرير عند الانتهاء.")
        asyncio.create_task(publish_task(context, drafts, targets, query.message.chat_id))
    elif query.data == 'add_new': context.user_data['state'] = 'linking'; await query.edit_message_text("أرسل اليوزر:")
    elif query.data.startswith('rem_'): 
        get_db().execute("DELETE FROM linked_chats WHERE chat_id=?", (query.data.split('_')[1],))
        await query.edit_message_text("✅ تم.")

if __name__ == '__main__':
    app = ApplicationBuilder().token(TOKEN).build()
    app.add_handler(CommandHandler('start', start))
    app.add_handler(CallbackQueryHandler(callback_handler))
    app.add_handler(MessageHandler(filters.TEXT | filters.Document.ALL, handle_msg))
    app.run_polling()
