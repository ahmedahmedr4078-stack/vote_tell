import sqlite3, asyncio, os, re, logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, KeyboardButton, Poll
from telegram.ext import ApplicationBuilder, ContextTypes, CommandHandler, MessageHandler, CallbackQueryHandler, filters

TOKEN = os.getenv("TOKEN")
DB_PATH = "multi_quiz.db"

# --- المحلل الاحترافي مع إضافة الترقيم ---
def parse_quizzes(text):
    # تقسيم النص بناءً على أي بداية سؤال (نجمة أو رقم)
    blocks = re.split(r'(?m)^\s*[\*١1]\.?\s+', text)
    quizzes = []
    
    # قائمة الأحرف للترقيم
    letters = ['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I', 'J']
    
    for i, block in enumerate(blocks[1:], 1): # i هو رقم السؤال
        lines = [l.strip() for l in block.split('\n') if l.strip()]
        if len(lines) < 3: continue
        
        # إضافة ترقيم للسؤال نفسه
        q = f"{i}. {lines[0]}"[:300]
        
        opts, c_idx, exp = [], 0, ""
        for line in lines[1:]:
            if line.lower().startswith(('#', 'شرح', 'تفسير')): 
                exp = line[1:].strip()[:200]
            elif re.match(r'^[\+\-\*\•]', line):
                opt = re.sub(r'^[\+\-\*\•]\s*', '', line).strip()
                
                # كشف الإجابة الصحيحة
                if opt.endswith(('=', '(صح)', '[صح]')):
                    c_idx = len(opts)
                    opt = re.sub(r'(=|\(صح\)|\[صح\])$', '', opt).strip()
                
                # إضافة الترقيم (A. B. C.) للخيار
                letter = letters[len(opts)] if len(opts) < len(letters) else ""
                opts.append(f"{letter}. {opt}"[:100])
        
        if q and len(opts) >= 2: quizzes.append({'q': q, 'opts': opts[:10], 'c': c_idx, 'e': exp})
    return quizzes

# --- نظام النشر مع العداد ---
async def publish_quizzes(update: Update, context: ContextTypes.DEFAULT_TYPE, target_id):
    query = update.callback_query
    drafts = context.user_data.get('drafts', [])
    targets = [target_id] if target_id != "all" else [c[0] for c in sqlite3.connect(DB_PATH).execute("SELECT chat_id FROM linked_chats").fetchall()]
    
    total = len(drafts)
    await query.edit_message_text(f"🚀 جاري نشر {total} سؤال مرقم...")
    
    for i, quiz in enumerate(drafts):
        for tid in targets:
            try:
                await context.bot.send_poll(
                    chat_id=tid, 
                    question=quiz['q'], 
                    options=quiz['opts'], 
                    type=Poll.QUIZ, 
                    correct_option_id=quiz['c'], 
                    explanation=quiz['e'], 
                    is_anonymous=True
                )
                await asyncio.sleep(1.8)
            except Exception as e: logging.error(f"Err: {e}")
            
    await query.edit_message_text(f"✅ تم الانتهاء! تم نشر {total} سؤال مرقم بنجاح.")

# --- الأزرار والحالة ---
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    kb = [[KeyboardButton("📝 إرسال بنك أسئلة"), KeyboardButton("⚙️ إدارة القنوات")]]
    await update.message.reply_text("مرحباً بك! البوت جاهز لنشر الأسئلة بالترقيم الاحترافي.", reply_markup=ReplyKeyboardMarkup(kb, resize_keyboard=True))

async def handle_incoming(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.message.text == "📝 إرسال بنك أسئلة":
        await update.message.reply_text("📥 أرسل الملف الآن (تنسيق: * رقم . سؤال)")
        context.user_data['state'] = 'waiting_file'
    elif update.message.document:
        content = (await (await context.bot.get_file(update.message.document.file_id)).download_as_bytearray()).decode('utf-8', errors='ignore')
        quizzes = parse_quizzes(content)
        if not quizzes: await update.message.reply_text("⚠️ لم أجد أسئلة! تأكد من التنسيق."); return
        context.user_data['drafts'] = quizzes
        await update.message.reply_text(f"✅ تم التعرف على {len(quizzes)} سؤال مرقم.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("نشر الكل", callback_data="pub_all")]]))
        context.user_data['state'] = None
    elif update.message.text == "⚙️ إدارة القنوات":
        # (دالة show_channels هنا)
        pass

if __name__ == '__main__':
    app = ApplicationBuilder().token(TOKEN).build()
    app.add_handler(CommandHandler('start', start))
    app.add_handler(CallbackQueryHandler(callback_handler))
    app.add_handler(MessageHandler(filters.TEXT | filters.Document.ALL, handle_incoming))
    app.run_polling()
