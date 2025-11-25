from telegram import Update, BotCommand, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup
from telegram.ext import (
    ApplicationBuilder, CommandHandler, MessageHandler, CallbackQueryHandler,
    ConversationHandler, ContextTypes, filters
)
from datetime import datetime, timedelta, timezone
import json
import os
from config import YOUR_BOT_TOKEN as TOKEN

# TOKEN = "YOUR_BOT_TOKEN"
STUDENTS_FILE = "students.json"
LOCAL_TZ = timezone(timedelta(hours=3))
REMIND_DELTA = timedelta(minutes=10)

ADD_STUDENT_NAME, ADD_STUDENT_TIME = range(2)


def load_students():
    try:
        with open(STUDENTS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []


def save_students(data):
    with open(STUDENTS_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


async def send_reminder_once(context: ContextTypes.DEFAULT_TYPE):
    d = context.job.data
    await context.bot.send_message(
        chat_id=d["chat_id"],
        text=f"⏰ Через 10 минут занятие с {d['name']} в {d['lesson_time']}."
    )


def schedule_one_lesson(job_queue, chat_id: int, name: str, start_part: str):
    now = datetime.now(LOCAL_TZ)
    hh, mm = map(int, start_part.split(":"))
    lesson_dt = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    notify_dt = lesson_dt - REMIND_DELTA
    if notify_dt > now:
        job_queue.run_once(
            send_reminder_once,
            when=notify_dt,
            data={"chat_id": chat_id, "name": name, "lesson_time": start_part},
            name=f"reminder-{chat_id}-{start_part}-{name}"
        )


async def restore_today_jobs(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    students = load_students()
    for student in students:
        lesson = student.get("lesson", "").strip()
        name = student.get("name", "").strip()
        if not lesson or not name:
            continue
        start_part = lesson.split("-")[0].strip()
        try:
            hh, mm = map(int, start_part.split(":"))
        except Exception:
            continue
        schedule_one_lesson(context.job_queue, chat_id, name, start_part)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    kb = ReplyKeyboardMarkup(
        [["Добавить ученика", "Посмотреть расписание"], ["Удалить ученика"]],
        resize_keyboard=True
    )
    await update.message.reply_text("Привет! Я бот-напоминалка. Восстанавливаю напоминания на сегодня…",
                                    reply_markup=kb)
    await restore_today_jobs(update, context)


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Команды:\n/start — запуск и восстановление напоминаний\n"
        "/add_student — добавить ученика\n"
        "/timetable — показать расписание\n"
        "/cancel — отменить ввод"
    )


async def post_init(application):
    await application.bot.set_my_commands([
        BotCommand("start", "Запуск бота"),
        BotCommand("help", "Помощь"),
        BotCommand("add_student", "Добавить ученика"),
        BotCommand("timetable", "Показать расписание"),
        BotCommand("cancel", "Отмена ввода"),
    ])


async def handle_menu_buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    if text == "Добавить ученика":
        return await add_student_start(update, context)
    if text == "Посмотреть расписание":
        return await timetable(update, context)
    if text == "Удалить ученика":
        return await remove_student_list(update, context)


async def add_student_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Введите имя ученика:")
    return ADD_STUDENT_NAME


async def add_student_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["name"] = update.message.text.strip()
    await update.message.reply_text("Введите время занятия (HH:MM или HH:MM-HH:MM):")
    return ADD_STUDENT_TIME


async def add_student_time(update: Update, context: ContextTypes.DEFAULT_TYPE):
    time_text = update.message.text.strip()
    name = context.user_data.get("name", "").strip()
    if not name:
        await update.message.reply_text("Имя не задано. Повторите ввод.")
        return ConversationHandler.END
    start_part = time_text.split("-")[0].strip()
    try:
        hh, mm = map(int, start_part.split(":"))
    except Exception:
        await update.message.reply_text("Время должно быть в формате HH:MM или HH:MM-HH:MM.")
        return ConversationHandler.END
    data = load_students()
    data.append({"name": name, "lesson": time_text})
    save_students(data)
    schedule_one_lesson(context.job_queue, update.effective_chat.id, name, start_part)
    await update.message.reply_text("Ученик добавлен и напоминание поставлено.")
    return ConversationHandler.END


async def timetable(update: Update, context: ContextTypes.DEFAULT_TYPE):
    data = load_students()
    if not data:
        await update.message.reply_text("Расписание пусто.")
        return
    lines = [f"{i + 1}. {s['name']} — {s['lesson']}" for i, s in enumerate(data)]
    await update.message.reply_text("Расписание:\n" + "\n".join(lines))


async def remove_student_list(update: Update, context: ContextTypes.DEFAULT_TYPE):
    data = load_students()
    if not data:
        await update.message.reply_text("В расписании нет учеников.")
        return
    keyboard = []
    for i, student in enumerate(data):
        keyboard.append([InlineKeyboardButton(f"{student['name']} — {student['lesson']}", callback_data=f"remove_{i}")])
    await update.message.reply_text("Выберите ученика для удаления:", reply_markup=InlineKeyboardMarkup(keyboard))


async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if q.data.startswith("remove_"):
        idx = int(q.data.split("_")[1])
        data = load_students()
        if 0 <= idx < len(data):
            removed = data.pop(idx)
            save_students(data)
            await q.message.reply_text(f"Удалён: {removed['name']} — {removed['lesson']}")
        else:
            await q.message.reply_text("Неверный индекс.")


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text("Отменено.")
    return ConversationHandler.END


def main():
    os.makedirs(os.path.dirname(STUDENTS_FILE) or ".", exist_ok=True)
    app = ApplicationBuilder().token(TOKEN).build()
    conv = ConversationHandler(
        entry_points=[
            MessageHandler(filters.Regex("^Добавить ученика$"), add_student_start),
            CommandHandler("add_student", add_student_start),
        ],
        states={
            ADD_STUDENT_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_student_name)],
            ADD_STUDENT_TIME: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_student_time)],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
    )
    app.add_handler(conv)
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("timetable", timetable))
    app.add_handler(CallbackQueryHandler(button_handler))
    app.add_handler(MessageHandler(filters.Regex("^(Добавить ученика|Посмотреть расписание|Удалить ученика)$"),
                                   handle_menu_buttons))
    app.post_init = post_init
    app.run_polling()


if __name__ == "__main__":
    main()
