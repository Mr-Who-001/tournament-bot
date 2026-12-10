"""SQLite storage and in-memory Excel export for tournament registrations."""
import io
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font


class Storage:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS registrations (
                    user_id INTEGER PRIMARY KEY, username TEXT NOT NULL,
                    fio TEXT NOT NULL, birthday TEXT NOT NULL,
                    student INTEGER NOT NULL CHECK(student IN (0, 1)),
                    faculty TEXT, study_group TEXT, student_number TEXT, institute TEXT
                );
                CREATE TABLE IF NOT EXISTS admins (user_id INTEGER PRIMARY KEY);
            ''')

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path)
        try:
            with db:
                yield db
        finally:
            db.close()

    def exists(self, user_id):
        with self.connect() as db:
            return db.execute('SELECT 1 FROM registrations WHERE user_id=?', (user_id,)).fetchone() is not None

    def register(self, user_id, data):
        with self.connect() as db:
            result = db.execute('''INSERT INTO registrations
                (user_id, username, fio, birthday, student, faculty, study_group, student_number, institute)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(user_id) DO NOTHING''',
                (user_id, data['username'], data['fio'], data['birthday'], int(data['student']),
                 data.get('faculty'), data.get('study_group'), data.get('student_number'), data.get('institute')))
            return result.rowcount == 1

    def admins(self):
        with self.connect() as db:
            return {row[0] for row in db.execute('SELECT user_id FROM admins')}

    def add_admin(self, user_id):
        with self.connect() as db:
            db.execute('INSERT OR IGNORE INTO admins VALUES (?)', (user_id,))

    def remove_admin(self, user_id):
        with self.connect() as db:
            db.execute('DELETE FROM admins WHERE user_id=?', (user_id,))

    def delete_user(self, username):
        with self.connect() as db:
            return db.execute('DELETE FROM registrations WHERE lower(username)=lower(?)',
                              (username.lstrip('@'),)).rowcount

    def export(self):
        book = Workbook()
        book.remove(book.active)
        with self.connect() as db:
            for student, name, extra, headers in (
                (1, 'MADI', 'faculty, study_group, student_number', ['Факультет', 'Группа', 'Номер зачётки']),
                (0, 'Uncap', 'institute', ['Институт']),
            ):
                sheet = book.create_sheet(name)
                sheet.append(['id', 'username', 'ФИО', 'Дата рождения', *headers])
                rows = db.execute(f'SELECT username, fio, birthday, {extra} FROM registrations WHERE student=? ORDER BY user_id', (student,))
                for number, row in enumerate(rows, 1):
                    sheet.append([number, *[safe_cell(value) for value in row]])
                for cell in sheet[1]:
                    cell.font = Font(bold=True)
                sheet.freeze_panes = 'A2'
                for col in sheet.columns:
                    sheet.column_dimensions[col[0].column_letter].width = min(45, max(14, max(len(str(cell.value or '')) for cell in col) + 2))
        output = io.BytesIO()
        book.save(output)
        output.seek(0)
        output.name = 'participants.xlsx'
        return output


def safe_cell(value):
    if isinstance(value, str) and value.lstrip().startswith(('=', '+', '-', '@')):
        return "'" + value
    return value
