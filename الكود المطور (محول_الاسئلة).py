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
    # تقسيم النص بناءً على النجمة التي تسبق الرقم (مثل *1.)
    blocks = re.split(r'(?m)^\*\d+\.', text)
    all_quizzes = []
    for block in blocks:
        if len(block.strip()) < 10: continue
        lines = [l.strip() for l in block.strip().split('\n') if l.strip()]
        
        q = lines[0] # السؤال
        opts, c_idx, exp = [], 0, ""
        
        for line in lines[1:]:
            if line.startswith('#'):
                exp = line[1:].strip()
                continue
            if line.startswith('+'):
                clean_opt = line[1:].strip()
                if clean_opt.endswith('='):
                    c_idx = len(opts)
                    clean_opt = clean_opt[:-1].strip()
                opts.append(clean_opt[:100])
        
        if q and len(opts) >= 2:
            all_quizzes.append({'q': q[:250], 'opts': opts, 'c': c_idx, 'e': exp[:190]})
    return all_quizzes

# --- المهام ---
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    kb = [[KeyboardButton("📝 إرسال بنك أسئلة")], [KeyboardButton("⚙️ إعدادات القنوات")]]
    await update.message.reply_text("مرحباً بك! أنا البوت الخاص بنشر بنك الأسئلة. أرسل ملف .txt أو نصاً للبدء.", reply_markup=ReplyKeyboardMarkup(kb, resize_keyboard=True))

async def handle_msg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_data = context.user_data
    text = update.message.text
    
    # 1. حالة ربط قناة جديدة
    if user_data.get('state') == 'linking':
        try:
            chat = await context.bot.get_chat(text)
            db_query("INSERT OR REPLACE INTO linked_chats (chat_id, title) VALUES (?, ?)", (str(chat.id), chat.title))
            await update.message.reply_text(f"✅ تم ربط قناة: {chat.title}")
        except Exception as e:
            await update.message.reply_text(f"❌ فشل الربط! تأكد أن البوت مشرف في القناة.\nالخطأ: {str(e)}")
        user_data['state'] = None
        return

    # 2. استقبال ملفات الأسئلة
    if update.message.document:
        file = await context.bot.get_file(update.message.document.file_id)
        content = await file.download_as_bytearray()
        try: text = content.decode('utf-8')
        except: text = content.decode('cp1256')
    
    if text == "📝 إرسال بنك أسئلة":
        await update.message.reply_text("أرسل الأسئلة الآن (ملف txt أو نص):")
        user_data['state'] = 'waiting_quiz'
    elif text == "⚙️ إعدادات القنوات":
        await show_channel_settings(update)
    elif user_data.get('state') == 'waiting_quiz':
        quizzes = parse_multiple_quizzes(text)
        if not quizzes:
            await update.message.reply_text("❌ لم أستطع فهم التنسيق. تأكد من وجود '*' قبل السؤال و '+' قبل الخيارات.")
            return
        user_data['drafts'] = quizzes
        user_data['selected'] = []
        user_data['state'] = None
        await update.message.reply_text(f"✅ تم التعرف على {len(quizzes)} سؤال.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("نشر الأسئلة", callback_data="show_menu")]]))

async def show_channel_settings(update: Update):
    chats = db_query("SELECT chat_id, title FROM linked_chats", fetch=True)
    kb = [[InlineKeyboardButton(f"❌ {c[1]}", callback_data=f"rem_{c[0]}")] for c in chats]
    kb.append([InlineKeyboardButton("🔗 ربط قناة جديدة", callback_data='add_new')])
    await update.message.reply_text("⚙️ إدارة القنوات:", reply_markup=InlineKeyboardMarkup(kb))

async def callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    data = query.data
    await query.answer()

    if data == 'add_new':
        context.user_data['state'] = 'linking'
        await query.edit_message_text("أرسل يوزر القناة (@channel) أو الآيدي الخاص بها:")
    elif data.startswith('rem_'):
        db_query("DELETE FROM linked_chats WHERE chat_id=?", (data.split('_')[1],))
        await query.edit_message_text("✅ تم الحذف.")
        await show_channel_settings(query)
    elif data == "show_menu":
        chats = db_query("SELECT chat_id, title FROM linked_chats", fetch=True)
        selected = context.user_data.get('selected', [])
        kb = [[InlineKeyboardButton(f"{'✅ ' if str(cid) in selected else '⬜️ '}{title}", callback_data=f"tog_{cid}")] for cid, title in chats]
        kb.append([InlineKeyboardButton("🚀 نشر في المختار", callback_data="pub_selected"), InlineKeyboardButton("📢 نشر في الكل", callback_data="pub_all")])
        await query.edit_message_text("🎯 اختر وجهة النشر:", reply_markup=InlineKeyboardMarkup(kb))
    elif data.startswith('tog_'):
        cid = data.split('_')[1]
        selected = context.user_data.setdefault('selected', [])
        if cid in selected: selected.remove(cid)
        else: selected.append(cid)
        await callback_handler(update, context) # تحديث
    elif data.startswith('pub_'):
        drafts = context.user_data.get('drafts', [])
        targets = [str(c[0]) for c in db_query("SELECT chat_id FROM linked_chats", fetch=True)] if data == "pub_all" else context.user_data.get('selected', [])
        
        if not targets:
            await query.edit_message_text("⚠️ لم يتم اختيار قنوات!")
            return
            
        await query.edit_message_text("⏳ جاري النشر...")
        sent = 0
        for quiz in drafts:
            for tid in targets:
                try: 
                    await context.bot.send_poll(tid, quiz['q'], quiz['opts'], type=Poll.QUIZ, correct_option_id=quiz['c'], explanation=quiz['e'], is_anonymous=True)
                    sent += 1
                except Exception as e: logging.error(f"Error: {e}")
                await asyncio.sleep(1.5)
        await query.edit_message_text(f"✅ تم الانتهاء! تم إرسال {sent} استطلاع.")

if __name__ == '__main__':
    app = ApplicationBuilder().token(TOKEN).build()
    app.add_handler(CommandHandler('start', start))
    app.add_handler(CallbackQueryHandler(callback_handler))
    app.add_handler(MessageHandler(filters.TEXT | filters.Document.ALL, handle_msg))
    print("🚀 البوت يعمل الآن!")
    app.run_polling()
