"""Telegram bot for esports tournament registration."""
import logging
import os
from pathlib import Path

from dotenv import load_dotenv
from storage import Storage
from validation import valid_name, valid_birthday, valid_group, valid_number

ROOT = Path(__file__).resolve().parent
FACULTIES = ['АТФ', 'ДСФ', 'ФДМ', 'КМФ', 'ЭФФ', 'ФЛ', 'ФУ', 'Экономический', 'ЗФ']
FACULTY_NAMES = ['Автомобильный транспорт', 'Дорожно-строительный', 'Дорожные и технологические машины',
                 'Конструкторско-механический', 'Энерго-экологический', 'Логистика и общетр. проблемы',
                 'Управление', 'Экономический', 'Заочный факультет']


def run():
    import telebot
    from telebot import types

    load_dotenv(ROOT / '.env')
    token = os.getenv('TELEGRAM_BOT_TOKEN', '').strip()
    if not token:
        raise SystemExit('Заполните TELEGRAM_BOT_TOKEN в .env')
    owners = {int(i.strip()) for i in os.getenv('ADMIN_IDS', '').split(',') if i.strip().isdigit()}
    if not owners:
        raise SystemExit('Укажите числовой Telegram ID владельца в ADMIN_IDS')
    channel = os.getenv('REQUIRED_CHANNEL', '').strip()
    if channel.lstrip('-').isdigit():
        channel = int(channel)
    title = os.getenv('TOURNAMENT_NAME', 'Турнир по Hearthstone')
    info = os.getenv('TOURNAMENT_INFO', 'Дата и время проведения будут объявлены позже.')
    storage = Storage(os.getenv('DB_PATH') or ROOT / 'user.db')
    banned = {word.strip().casefold() for word in os.getenv('BLOCKED_WORDS', '').split(',') if word.strip()}
    bot = telebot.TeleBot(token, skip_pending=True, threaded=False)
    drafts = {}  # One independent registration state per Telegram user ID.
    admin_actions = {}

    def is_admin(uid):
        return uid in owners or uid in storage.admins()

    def subscribed(uid):
        if not channel:
            return True
        try:
            member = bot.get_chat_member(channel, uid)
            return member.status in ('member', 'administrator', 'creator') or (
                member.status == 'restricted' and getattr(member, 'is_member', False))
        except Exception:
            logging.warning('Не удалось проверить подписку; проверьте настройки канала и права бота.')
            return False

    def keyboard(*buttons):
        result = types.InlineKeyboardMarkup(row_width=1)
        for label, code in buttons:
            result.add(types.InlineKeyboardButton(label, callback_data=code))
        return result

    def reset(uid):
        drafts.pop(uid, None)
        admin_actions.pop(uid, None)

    def begin(user):
        uid = user.id
        reset(uid)
        if storage.exists(uid):
            bot.send_message(uid, 'Вы уже зарегистрированы.')
        elif not user.username:
            bot.send_message(uid, 'Укажите имя пользователя в Telegram и повторите /reg.')
        elif not subscribed(uid):
            bot.send_message(uid, 'Для регистрации подпишитесь на канал организатора.',
                             reply_markup=keyboard(('Проверить подписку', 'subscription')))
        else:
            drafts[uid] = {'step': 'student', 'username': user.username}
            bot.send_message(uid, 'Вы обучаетесь в МАДИ?\nДанные анкеты будут сохранены организатором турнира. Продолжайте только если согласны.',
                             reply_markup=keyboard(('Да', 'student:1'), ('Нет', 'student:0'), ('Отмена', 'cancel')))

    @bot.message_handler(commands=['start'], chat_types=['private'])
    def start(message):
        uid = message.from_user.id
        reset(uid)
        for image in ('photo_2025-02-11_19-16-59.jpg', 'Hearthstone.jpg'):
            path = ROOT / 'photo' / image
            if path.exists():
                with path.open('rb') as photo:
                    bot.send_photo(uid, photo)
        bot.send_message(uid, f'{title}\n{info}', reply_markup=keyboard(('Зарегистрироваться', 'register')))

    @bot.message_handler(commands=['reg'], chat_types=['private'])
    def register(message):
        begin(message.from_user)

    @bot.message_handler(commands=['help', 'cancel'], chat_types=['private'])
    def help_command(message):
        uid = message.from_user.id
        reset(uid)
        text = '/start — начало\n/reg — регистрация\n/cancel — отмена\n/help — помощь'
        if is_admin(uid):
            text += '\n/admin — управление турниром'
        bot.send_message(uid, text)

    @bot.message_handler(commands=['admin'], chat_types=['private'])
    def admin(message):
        uid = message.from_user.id
        reset(uid)
        if is_admin(uid):
            bot.send_message(uid, 'Меню администратора', reply_markup=keyboard(
                ('Добавить администратора', 'admin:add'), ('Удалить администратора', 'admin:remove'),
                ('Список администраторов', 'admin:list'), ('Удалить участника', 'admin:delete'), ('Экспорт Excel', 'admin:export')))

    def confirm(uid, draft):
        draft['step'] = 'confirm'
        text = f"ФИО: {draft['fio']}\nДата рождения: {draft['birthday']}"
        if draft['student']:
            text += f"\nФакультет: {draft['faculty']}\nГруппа: {draft['study_group']}\nНомер: {draft['student_number']}"
        else:
            text += f"\nИнститут: {draft['institute']}"
        bot.send_message(uid, text + '\nВсё верно?', reply_markup=keyboard(('Да', 'confirm'), ('Начать заново', 'register'), ('Отмена', 'cancel')))

    @bot.callback_query_handler(func=lambda call: True)
    def callback(call):
        uid = call.from_user.id
        if not call.message or call.message.chat.type != 'private' or call.message.chat.id != uid:
            bot.answer_callback_query(call.id, 'Команды доступны только в личном чате.')
            return
        bot.answer_callback_query(call.id)
        code = call.data
        draft = drafts.get(uid)
        if code in ('register', 'subscription'):
            begin(call.from_user)
        elif code == 'cancel':
            reset(uid)
            bot.send_message(uid, 'Регистрация отменена.')
        elif code.startswith('admin:'):
            if not is_admin(uid):
                return
            action = code.split(':', 1)[1]
            if action in ('add', 'remove') and uid not in owners:
                bot.send_message(uid, 'Управлять администраторами может только владелец.')
            elif action == 'list':
                bot.send_message(uid, ', '.join(map(str, sorted(owners | storage.admins()))))
            elif action == 'export':
                bot.send_document(uid, storage.export())
            elif action in ('add', 'remove', 'delete'):
                reset(uid)
                admin_actions[uid] = action
                bot.send_message(uid, 'Введите @username участника.' if action == 'delete' else 'Введите числовой Telegram ID администратора.')
        elif draft and draft['step'] == 'student' and code in ('student:0', 'student:1'):
            draft['student'] = code.endswith('1')
            draft['step'] = 'fio'
            bot.send_message(uid, 'Укажите ФИО.')
        elif draft and draft['step'] == 'faculty' and code.startswith('faculty:'):
            index = code.split(':', 1)[1]
            if index.isdigit() and int(index) < len(FACULTIES):
                draft['faculty'] = FACULTIES[int(index)]
                draft['step'] = 'study_group'
                bot.send_message(uid, 'Укажите учебную группу.')
        elif draft and draft['step'] == 'confirm' and code == 'confirm':
            if not subscribed(uid):
                bot.send_message(uid, 'Подписка не подтверждена. Повторите /reg.')
                reset(uid)
                return
            result = storage.register(uid, draft)
            reset(uid)
            bot.send_message(uid, 'Регистрация подтверждена!' if result else 'Вы уже зарегистрированы.')
        else:
            bot.send_message(uid, 'Кнопка больше не актуальна. Для начала используйте /reg.')

    @bot.message_handler(content_types=['text'], chat_types=['private'])
    def message_reply(message):
        uid = message.from_user.id
        value = message.text.strip()
        action = admin_actions.pop(uid, None)
        if action:
            if not is_admin(uid):
                return
            if action == 'delete':
                bot.send_message(uid, 'Участник удалён.' if value.startswith('@') and storage.delete_user(value) else 'Участник не найден. Проверьте @username.')
            elif uid in owners and value.isdigit() and int(value) > 0:
                target = int(value)
                if action == 'add':
                    storage.add_admin(target)
                elif target not in owners:
                    storage.remove_admin(target)
                else:
                    bot.send_message(uid, 'Нельзя удалить владельца из ADMIN_IDS.')
                    return
                bot.send_message(uid, 'Изменения сохранены.')
            else:
                bot.send_message(uid, 'Некорректный ID или недостаточно прав.')
            return
        draft = drafts.get(uid)
        if not draft:
            bot.send_message(uid, 'Используйте /reg или /help.')
            return
        if any(word.casefold() in banned for word in value.split()):
            bot.send_message(uid, 'Запрещённое слово. Повторите ввод.')
            return
        step = draft['step']
        if step == 'fio' and valid_name(value):
            draft.update(fio=value, step='birthday')
            bot.send_message(uid, 'Введите дату рождения (ДД.ММ.ГГГГ).')
        elif step == 'birthday' and valid_birthday(value):
            draft['birthday'] = value
            if draft['student']:
                draft['step'] = 'faculty'
                bot.send_message(uid, 'Выберите факультет.', reply_markup=keyboard(*[(name, f'faculty:{i}') for i, name in enumerate(FACULTY_NAMES)]))
            else:
                draft['step'] = 'institute'
                bot.send_message(uid, 'Укажите название института.')
        elif step == 'study_group' and valid_group(value):
            draft.update(study_group=value, step='student_number')
            bot.send_message(uid, 'Введите номер студенческого билета/зачётной книжки (6–8 символов).')
        elif step == 'student_number' and valid_number(value):
            draft['student_number'] = value
            confirm(uid, draft)
        elif step == 'institute' and 1 <= len(value) <= 80:
            draft['institute'] = value
            confirm(uid, draft)
        else:
            bot.send_message(uid, 'Некорректный ввод для текущего шага. Повторите или используйте /cancel.')

    logging.info('Бот запущен.')
    bot.infinity_polling(allowed_updates=['message', 'callback_query'])


if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    run()
