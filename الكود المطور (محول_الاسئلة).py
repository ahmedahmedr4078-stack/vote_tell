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

# --- المحلل الذكي (يدعم كل الصيغ) ---
def parse_multiple_quizzes(text):
    # تقسيم ذكي للأسئلة
    blocks = re.split(r'(?m)^\s*(?:\d+[\.\-\)]|[\*•\-#])\s+', text)
    all_quizzes = []
    for block in blocks:
        if len(block.strip()) < 5: continue
        lines = block.strip().split('\n')
        q = lines[0].strip()[:250]
        opts, c_idx, exp = [], 0, ""
        for line in lines[1:]:
            line = line.strip()
            # كشف الخيارات (أرقام، حروف، رموز)
            if re.match(r'^[\+\-\*\•\d\u0621-\u064A\a-zA-Z][\.\-\)\s]', line):
                clean_opt = re.sub(r'^[\+\-\*\•\d\u0621-\u064A\a-zA-Z][\.\-\)\s]*', '', line).strip()
                # كشف الإجابة الصحيحة بأي شكل
                if re.search(r'(=|\(صح\)|\[صح\]|\*|\(true\))$', clean_opt, re.IGNORECASE):
                    c_idx = len(opts)
                    clean_opt = re.sub(r'(=|\(صح\)|\[صح\]|\*|\(true\))', '', clean_opt, flags=re.IGNORECASE).strip()
                opts.append(clean_opt[:100])
            elif re.match(r'^(#|شرح|تفسير|ملاحظة)', line, re.IGNORECASE):
                exp = re.sub(r'^(#|شرح:|تفسير:|ملاحظة:)', '', line, flags=re.IGNORECASE).strip()[:190]
        if q and 2 <= len(opts) <= 10:
            all_quizzes.append({'q': q, 'opts': opts, 'c': c_idx, 'e': exp})
    return all_quizzes

# --- المهام ---
async def send_single_poll(context, chat_id, quiz):
    try:
        await context.bot.send_poll(chat_id, quiz['q'], quiz['opts'], type=Poll.QUIZ, 
                                    correct_option_id=quiz['c'], explanation=quiz['e'], is_anonymous=True)
        return True
    except: return False

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    kb = [[KeyboardButton("📝 إرسال بنك أسئلة")], [KeyboardButton("⚙️ إعدادات القنوات")]]
    await update.message.reply_text("مرحباً! أرسل أسئلتك كنص أو كملف txt.", reply_markup=ReplyKeyboardMarkup(kb, resize_keyboard=True))

async def handle_msg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    
    # معالجة الملفات
    if update.message.document:
        file = await context.bot.get_file(update.message.document.file_id)
        content = await file.download_as_bytearray()
        text = content.decode('utf-8')
    
    if text == "📝 إرسال بنك أسئلة":
        await update.message.reply_text("أرسل الأسئلة (نص أو ملف txt):")
        context.user_data['state'] = 'waiting_quiz'
        return
    
    if context.user_data.get('state') == 'waiting_quiz':
        quizzes = parse_multiple_quizzes(text)
        if not quizzes:
            await update.message.reply_text("❌ لم أستطع فهم التنسيق. تأكد من وجود سؤال وخيارات.")
            return
        context.user_data['drafts'] = quizzes
        context.user_data['selected'] = []
        await update.message.reply_text(f"✅ تم التعرف على {len(quizzes)} سؤال. هل تريد البدء بالنشر؟", 
                                       reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("نعم، اختر القنوات", callback_data="show_menu")]]))
        context.user_data['state'] = None
    
    # ... (بقية منطق إعدادات القنوات كما كان) ...
    elif text == "⚙️ إعدادات القنوات":
        chats = db_query("SELECT chat_id, title FROM linked_chats", fetch=True)
        kb = [[InlineKeyboardButton(f"❌ {c[1]}", callback_data=f"rem_{c[0]}")] for c in chats]
        kb.append([InlineKeyboardButton("🔗 ربط قناة", callback_data='add_new')])
        await update.message.reply_text("إدارة القنوات:", reply_markup=InlineKeyboardMarkup(kb))

async def show_selection_menu(update, context):
    query = update.callback_query
    chats = db_query("SELECT chat_id, title FROM linked_chats", fetch=True)
    selected = context.user_data.get('selected', [])
    kb = [[InlineKeyboardButton(f"{'✅ ' if str(cid) in selected else '⬜️ '}{title}", callback_data=f"tog_{cid}")] for cid, title in chats]
    kb.append([InlineKeyboardButton("🚀 نشر", callback_data="pub_selected"), InlineKeyboardButton("📢 الكل", callback_data="pub_all")])
    await query.edit_message_text("🎯 اختر وجهة النشر:", reply_markup=InlineKeyboardMarkup(kb))

async def callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    data = query.data
    await query.answer()

    if data == "show_menu": await show_selection_menu(update, context)
    elif data.startswith('tog_'):
        cid = data.split('_')[1]
        if cid in context.user_data['selected']: context.user_data['selected'].remove(cid)
        else: context.user_data['selected'].append(cid)
        await show_selection_menu(update, context)
    elif data.startswith('pub_'):
        drafts = context.user_data.get('drafts', [])
        targets = [str(c[0]) for c in db_query("SELECT chat_id FROM linked_chats", fetch=True)] if data == "pub_all" else context.user_data.get('selected', [])
        
        await query.edit_message_text("⏳ جاري النشر المتسلسل...")
        sent = 0
        for quiz in drafts:
            for tid in targets:
                if await send_single_poll(context, tid, quiz): sent += 1
                await asyncio.sleep(1.5)
        await query.edit_message_text(f"✅ تم الانتهاء! تم إرسال {sent} استطلاع.")
    elif data == 'add_new': await query.edit_message_text("أرسل يوزر القناة (@) أو الآيدي:")

if __name__ == '__main__':
    print("🚀 البوت يعمل الآن - نسخة شاملة!")
    app = ApplicationBuilder().token(TOKEN).build()
    app.add_handler(CommandHandler('start', start))
    app.add_handler(CallbackQueryHandler(callback_handler))
    app.add_handler(MessageHandler(filters.TEXT | filters.Document.ALL, handle_msg))
    app.run_polling()
