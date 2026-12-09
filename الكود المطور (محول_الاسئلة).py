import sqlite3
import logging
import asyncio
import os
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

# --- محرك التحليل ---
def parse_multiple_quizzes(text):
    raw_blocks = text.split('*')
    all_quizzes = []
    for block in raw_blocks:
        if not block.strip(): continue
        lines = block.strip().split('\n')
        q = lines[0].strip()[:250]
        opts, c_idx, exp = [], 0, ""
        for line in lines[1:]:
            line = line.strip()
            if line.startswith('+'):
                opt = line[1:].strip()
                if opt.endswith('='):
                    c_idx = len(opts); opt = opt[:-1].strip()
                opts.append(opt[:100])
            elif line.startswith('#'):
                exp = line[1:190].strip()
        if q and 2 <= len(opts) <= 10:
            all_quizzes.append({'q': q, 'opts': opts, 'c': c_idx, 'e': exp})
    return all_quizzes

# --- إرسال سؤال واحد ---
async def send_single_poll(context, chat_id, quiz):
    try:
        await context.bot.send_poll(chat_id, quiz['q'], quiz['opts'], type=Poll.QUIZ, 
                                    correct_option_id=quiz['c'], explanation=quiz['e'], is_anonymous=True)
        return True
    except Exception as e:
        logging.error(f"Error sending to {chat_id}: {e}")
        return False

# --- الأوامر ---
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    kb = [[KeyboardButton("📝 إرسال بنك أسئلة")], [KeyboardButton("⚙️ إعدادات القنوات")]]
    await update.message.reply_text("مرحباً بك! اختر إجراءً:", reply_markup=ReplyKeyboardMarkup(kb, resize_keyboard=True))

async def handle_msg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    if text == "📝 إرسال بنك أسئلة":
        await update.message.reply_text("أرسل الأسئلة الآن (كل سؤال يبدأ بـ *):")
        context.user_data['state'] = 'waiting_quiz'
    elif text == "⚙️ إعدادات القنوات":
        chats = db_query("SELECT chat_id, title FROM linked_chats", fetch=True)
        kb = [[InlineKeyboardButton(f"❌ {c[1]}", callback_data=f"rem_{c[0]}")] for c in chats]
        kb.append([InlineKeyboardButton("🔗 ربط قناة جديدة", callback_data='add_new')])
        await update.message.reply_text("إدارة القنوات:", reply_markup=InlineKeyboardMarkup(kb))
    
    elif context.user_data.get('state') == 'waiting_quiz':
        quizzes = parse_multiple_quizzes(text)
        if not quizzes:
            await update.message.reply_text("❌ صيغة خاطئة. تأكد من البدء بـ * للسؤال و + للإجابات.")
            return
        context.user_data['drafts'] = quizzes
        context.user_data['selected'] = []
        context.user_data['state'] = None
        await show_selection_menu(update, context, is_new=True)
    
    elif context.user_data.get('state') == 'link':
        try:
            c = await context.bot.get_chat(text)
            db_query("INSERT OR REPLACE INTO linked_chats (chat_id, title) VALUES (?, ?)", (str(c.id), c.title))
            await update.message.reply_text(f"✅ تم ربط: {c.title}")
            context.user_data['state'] = None
        except: await update.message.reply_text("❌ فشل الربط. تأكد أن البوت مشرف في القناة.")

async def show_selection_menu(update, context, is_new=False):
    chats = db_query("SELECT chat_id, title FROM linked_chats", fetch=True)
    selected = context.user_data.get('selected', [])
    kb = [[InlineKeyboardButton(f"{'✅ ' if str(cid) in selected else '⬜️ '}{title}", callback_data=f"tog_{cid}")] for cid, title in chats]
    kb.append([InlineKeyboardButton("🚀 نشر", callback_data="pub_selected"), InlineKeyboardButton("📢 الكل", callback_data="pub_all")])
    kb.append([InlineKeyboardButton("❌ إلغاء", callback_data="cancel")])
    
    msg = "🎯 اختر وجهة النشر:"
    if is_new: await update.message.reply_text(msg, reply_markup=InlineKeyboardMarkup(kb))
    else: await update.callback_query.edit_message_text(msg, reply_markup=InlineKeyboardMarkup(kb))

async def callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    data = query.data
    await query.answer()

    if data == 'add_new':
        context.user_data['state'] = 'link'
        await query.edit_message_text("أرسل معرف القناة (@channel) أو الآيدي:")
    elif data == 'cancel':
        await query.edit_message_text("تم الإلغاء.")
    elif data.startswith('tog_'):
        cid = data.split('_')[1]
        if cid in context.user_data['selected']: context.user_data['selected'].remove(cid)
        else: context.user_data['selected'].append(cid)
        await show_selection_menu(update, context)
    elif data.startswith('pub_'):
        drafts = context.user_data.get('drafts', [])
        targets = [str(c[0]) for c in db_query("SELECT chat_id FROM linked_chats", fetch=True)] if data == "pub_all" else context.user_data.get('selected', [])
        
        if not targets:
            await query.message.reply_text("⚠️ لم يتم اختيار قنوات!")
            return
        
        await query.edit_message_text("⏳ جاري الإرسال المتسلسل (الرجاء الانتظار)...")
        
        sent_count = 0
        for quiz in drafts:
            for tid in targets:
                if await send_single_poll(context, tid, quiz):
                    sent_count += 1
                await asyncio.sleep(1.5) # تأخير إجباري لضمان الترتيب وعدم الحظر
        
        await query.edit_message_text(f"✅ تم الانتهاء. تم إرسال {sent_count} استطلاع بنجاح.")

if __name__ == '__main__':
    app = ApplicationBuilder().token(TOKEN).build()
    app.add_handler(CommandHandler('start', start))
    app.add_handler(CallbackQueryHandler(callback_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_msg))
    app.run_polling()
