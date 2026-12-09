import sqlite3
import asyncio
import os
import re
from telegram import Update, Poll
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, filters, ContextTypes

# --- الإعدادات ---
# تأكد من وضع التوكن في ملف .env أو استبدال os.getenv بـ "TOKEN_HERE"
TOKEN = os.getenv("TOKEN") 
DB_PATH = "multi_quiz.db"

# --- قاعدة البيانات ---
def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute('CREATE TABLE IF NOT EXISTS linked_chats (chat_id TEXT PRIMARY KEY, title TEXT)')
    conn.commit()
    conn.close()

init_db()

# --- المحلل (النسخة النهائية) ---
def parse_multiple_quizzes(text):
    # يبحث عن أي سؤال يبدأ بـ * متبوع برقم ثم نقطة
    blocks = re.split(r'(?m)^\*\d+\.', text)
    all_quizzes = []
    for part in blocks[1:]:
        lines = [l.strip() for l in part.strip().split('\n') if l.strip()]
        if len(lines) < 3: continue
        q = lines[0]
        opts, c_idx, exp = [], 0, ""
        for line in lines[1:]:
            if line.startswith('#'): exp = line[1:].strip()
            elif line.startswith('+'):
                opt = line[1:].strip()
                if opt.endswith('='): 
                    c_idx = len(opts)
                    opt = opt[:-1].strip()
                opts.append(opt)
        if q and len(opts) >= 2: 
            all_quizzes.append({'q': q[:300], 'opts': opts[:10], 'c': c_idx, 'e': exp[:200]})
    return all_quizzes

# --- الأوامر ---
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🚀 أهلاً بك! بوت بنك الأسئلة يعمل الآن.\n\n"
        "الأوامر المتاحة:\n"
        "/link @username - لربط قناة جديدة (يجب أن يكون البوت مشرفاً)\n"
        "/list - لعرض القنوات المرتبطة\n"
        "/remove @username - لحذف قناة\n\n"
        "أرسل ملف .txt يحتوي على الأسئلة وسأقوم بنشرها فوراً."
    )

async def link_chat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("استخدم: /link @username")
        return
    try:
        chat = await context.bot.get_chat(context.args[0])
        conn = sqlite3.connect(DB_PATH)
        conn.execute("INSERT OR REPLACE INTO linked_chats VALUES (?, ?)", (str(chat.id), chat.title))
        conn.commit()
        conn.close()
        await update.message.reply_text(f"✅ تم ربط القناة: {chat.title}")
    except Exception as e:
        await update.message.reply_text(f"❌ فشل الربط! تأكد أن البوت مشرف في القناة.\nالخطأ: {e}")

async def list_chats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    conn = sqlite3.connect(DB_PATH)
    chats = conn.execute("SELECT title FROM linked_chats").fetchall()
    conn.close()
    if not chats: await update.message.reply_text("لا توجد قنوات مرتبطة.")
    else: await update.message.reply_text("القنوات المرتبطة:\n" + "\n".join([c[0] for c in chats]))

async def remove_chat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args: return
    chat_username = context.args[0]
    conn = sqlite3.connect(DB_PATH)
    # حذف القناة بناءً على اليوزر (تقريب) أو ببساطة المسح إذا كنت تعرف الآيدي
    conn.execute("DELETE FROM linked_chats WHERE title LIKE ?", (f"%{chat_username}%",))
    conn.commit()
    conn.close()
    await update.message.reply_text("✅ تم تنفيذ أمر الحذف (إن وجدت).")

async def handle_docs(update: Update, context: ContextTypes.DEFAULT_TYPE):
    file = await context.bot.get_file(update.message.document.file_id)
    content = (await file.download_as_bytearray()).decode('utf-8', errors='ignore')
    quizzes = parse_multiple_quizzes(content)
    
    if not quizzes:
        await update.message.reply_text("❌ لم أجد أسئلة بالتنسيق الصحيح في الملف.")
        return
    
    conn = sqlite3.connect(DB_PATH)
    targets = [c[0] for c in conn.execute("SELECT chat_id FROM linked_chats").fetchall()]
    conn.close()
    
    if not targets:
        await update.message.reply_text("❌ لم يتم ربط أي قناة! استخدم /link أولاً.")
        return

    await update.message.reply_text(f"✅ تم التعرف على {len(quizzes)} سؤال. جاري النشر...")
    for q in quizzes:
        for tid in targets:
            try:
                await context.bot.send_poll(tid, q['q'], q['opts'], type=Poll.QUIZ, correct_option_id=q['c'], explanation=q['e'], is_anonymous=True)
                await asyncio.sleep(1.5)
            except Exception as e:
                print(f"Error: {e}")

if __name__ == '__main__':
    app = ApplicationBuilder().token(TOKEN).build()
    app.add_handler(CommandHandler('start', start))
    app.add_handler(CommandHandler('link', link_chat))
    app.add_handler(CommandHandler('list', list_chats))
    app.add_handler(CommandHandler('remove', remove_chat))
    app.add_handler(MessageHandler(filters.Document.ALL, handle_docs))
    print("🚀 البوت يعمل الآن بكفاءة!")
    app.run_polling()
