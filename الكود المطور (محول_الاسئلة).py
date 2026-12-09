import sqlite3
import logging
import asyncio
import os
import re
from dotenv import load_dotenv
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup, Poll
from telegram.ext import ApplicationBuilder, ContextTypes, CommandHandler, MessageHandler, CallbackQueryHandler, filters

# 🔴 الإعدادات
load_dotenv()
TOKEN = os.getenv("TOKEN")
ADMIN_ID = os.getenv("ADMIN_ID") # أضفنا معرفك عشان التنبيهات

logging.basicConfig(format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', level=logging.INFO)

# --- قاعدة البيانات ---
def init_db():
    conn = sqlite3.connect('multi_quiz.db', check_same_thread=False)
    c = conn.cursor()
    c.execute('CREATE TABLE IF NOT EXISTS linked_chats (chat_id TEXT PRIMARY KEY, title TEXT)')
    conn.commit()
    conn.close()

init_db()

def db_query(query, params=(), fetch=False):
    conn = sqlite3.connect('multi_quiz.db', check_same_thread=False)
    c = conn.cursor()
    c.execute(query, params)
    res = c.fetchall() if fetch else None
    conn.commit()
    conn.close()
    return res

# --- المحلل الذكي ---
def parse_multiple_quizzes(text):
    pattern = r'\*\d+\.'
    parts = re.split(pattern, text)
    all_quizzes = []
    for part in parts[1:]:
        lines = [l.strip() for l in part.strip().split('\n') if l.strip()]
        if not lines: continue
        q = lines[0]
        opts, c_idx, exp = [], 0, ""
        for line in lines[1:]:
            if line.startswith('#'):
                exp = line[1:].strip()
                continue
            if line.startswith('+'):
                opt_text = line[1:].strip()
                if opt_text.endswith('='):
                    c_idx = len(opts)
                    opt_text = opt_text[:-1].strip()
                opts.append(opt_text)
        if q and len(opts) >= 2:
            all_quizzes.append({'q': q, 'opts': opts, 'c': c_idx, 'e': exp})
    return all_quizzes

# --- إرسال ذكي مع قص النصوص ---
async def send_single_poll(context, chat_id, quiz, quiz_index):
    try:
        # 1. قص النصوص للحد المسموح
        q_text = quiz['q'][:300]
        e_text = quiz['e'][:200] if quiz['e'] else None
        clean_opts = [opt[:100] for opt in quiz['opts']]
        
        await context.bot.send_poll(
            chat_id=chat_id, question=q_text, options=clean_opts, 
            type=Poll.QUIZ, correct_option_id=quiz['c'], 
            explanation=e_text, is_anonymous=True
        )
        return True
    except Exception as e:
        # تنبيهك في حالة الفشل
        if ADMIN_ID:
            await context.bot.send_message(chat_id=ADMIN_ID, text=f"⚠️ فشل إرسال السؤال {quiz_index+1}:\n{quiz['q'][:50]}...\nالسبب: {e}")
        return False

# --- الأوامر ---
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    kb = [[KeyboardButton("📝 إرسال بنك أسئلة")], [KeyboardButton("⚙️ إعدادات القنوات")]]
    await update.message.reply_text("البوت جاهز. أرسل ملف الأسئلة (.txt):", reply_markup=ReplyKeyboardMarkup(kb, resize_keyboard=True))

async def handle_msg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_data = context.user_data
    text = update.message.text
    if update.message.document:
        file = await context.bot.get_file(update.message.document.file_id)
        content = await file.download_as_bytearray()
        try: text = content.decode('utf-8')
        except: text = content.decode('cp1256')
    
    if text == "📝 إرسال بنك أسئلة":
        user_data['state'] = 'waiting_quiz'
        await update.message.reply_text("أرسل الملف الآن:")
    elif user_data.get('state') == 'waiting_quiz':
        quizzes = parse_multiple_quizzes(text)
        if not quizzes:
            await update.message.reply_text("❌ لم أجد أسئلة بالتنسيق المطلوب (*1.).")
            return
        user_data['drafts'] = quizzes
        user_data['state'] = None
        await update.message.reply_text(f"✅ تم التعرف على {len(quizzes)} سؤال.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("نشر", callback_data="show_menu")]]))

async def callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    data = query.data
    await query.answer()

    if data == "show_menu":
        chats = db_query("SELECT chat_id, title FROM linked_chats", fetch=True)
        kb = [[InlineKeyboardButton(f"{title}", callback_data=f"tog_{cid}")] for cid, title in chats]
        kb.append([InlineKeyboardButton("🚀 نشر الكل", callback_data="pub_all")])
        await query.edit_message_text("اختر وجهة النشر:", reply_markup=InlineKeyboardMarkup(kb))
    
    elif data.startswith('pub_'):
        drafts = context.user_data.get('drafts', [])
        targets = [str(c[0]) for c in db_query("SELECT chat_id FROM linked_chats", fetch=True)]
        
        await query.edit_message_text(f"⏳ جاري إرسال {len(drafts)} سؤال...")
        for i, quiz in enumerate(drafts):
            for tid in targets:
                await send_single_poll(context, tid, quiz, i)
                await asyncio.sleep(1.5)
        await query.edit_message_text("✅ تم الانتهاء من الإرسال.")

if __name__ == '__main__':
    app = ApplicationBuilder().token(TOKEN).build()
    app.add_handler(CommandHandler('start', start))
    app.add_handler(CallbackQueryHandler(callback_handler))
    app.add_handler(MessageHandler(filters.TEXT | filters.Document.ALL, handle_msg))
    print("🚀 البوت يعمل!")
    app.run_polling()
