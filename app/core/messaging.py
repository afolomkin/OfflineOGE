"""Auto-split from start.py (classes: MessageManager)."""

from __future__ import annotations

from datetime import datetime

from app import _state  # noqa: F401  (совместимость с прежними импортами)
from app.core import db_pool

#: Прежний таймаут ожидания блокировки (``sqlite3.connect`` по умолчанию 5 с).
#: Страница сообщений и окно чата опрашивают базу каждые 5 секунд, поэтому
#: короткое ожидание сохраняется и в пуле.
TIMEOUT = 5.0


def _fetch_dicts(cursor) -> list[dict]:
    """Строки как словари без установки ``row_factory`` на соединении пула.

    Соединение общее для потока и других модулей, поэтому его настройки
    чтения не меняются ради одного вызова.
    """
    if cursor.description is None:
        return []
    columns = [column[0] for column in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


def _fetch_dict(cursor) -> dict | None:
    if cursor.description is None:
        return None
    columns = [column[0] for column in cursor.description]
    row = cursor.fetchone()
    return dict(zip(columns, row)) if row is not None else None


def _rollback(conn) -> None:
    """Откатывает незавершённую транзакцию, не скрывая исходную ошибку."""
    try:
        conn.rollback()
    except Exception:  # noqa: BLE001 — исходная ошибка важнее
        pass


class MessageManager:
    """Класс для работы с системой сообщений между учителем и учениками."""

    def __init__(self, db_path):
        """Сохраняет путь к SQLite-базе и инициализирует подключение."""
        self.db_path = db_path
        self._has_reply_column: bool | None = None
        self._has_review_column: bool | None = None

    def get_connection(self):
        """Соединение из общего пула.

        Закрывать его не нужно: пул держит одно соединение на поток и путь
        к базе, а следующий вызов вернёт то же самое.
        """
        return db_pool.get_connection(self.db_path, timeout=TIMEOUT)

    def read_connection(self):
        """Короткое read-only соединение для опроса и чтения сообщений."""
        return db_pool.read_connection(self.db_path, timeout=TIMEOUT)

    def _reply_column_exists(self, cursor) -> bool:
        """Наличие колонки reply_to_message_id (один PRAGMA на экземпляр)."""
        if self._has_reply_column is None:
            cursor.execute("PRAGMA table_info(messages)")
            self._has_reply_column = "reply_to_message_id" in {
                column[1] for column in cursor.fetchall()
            }
        return self._has_reply_column

    def _review_column_exists(self, cursor) -> bool:
        """Наличие колонки review_test_id (один PRAGMA на экземпляр)."""
        if self._has_review_column is None:
            cursor.execute("PRAGMA table_info(messages)")
            self._has_review_column = "review_test_id" in {
                column[1] for column in cursor.fetchall()
            }
        return self._has_review_column

    def send_message(self, student_id, sender_type, message_text, sender_id=None, task_image=None, reply_to_message_id=None, review_test_id=None):
        """
        Отправка сообщения.

        Args:
            student_id: ID ученика
            sender_type: 'teacher' или 'student'
            message_text: Текст сообщения
            sender_id: ID отправителя (для ученика)
            task_image: Относительный путь к изображению задания (например, "1/1_1234567.jpg")
            reply_to_message_id: ID сообщения, на которое отвечают (опционально)
            review_test_id: id записи test_history для кнопки «Открыть решение»
                (используется письмом о решённом варианте учителя)

        Returns:
            ID созданного сообщения
        """
        conn = self.get_connection()
        cursor = conn.cursor()

        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        try:
            if not self._reply_column_exists(cursor):
                cursor.execute("ALTER TABLE messages ADD COLUMN reply_to_message_id INTEGER")
                conn.commit()
                self._has_reply_column = True
            if not self._review_column_exists(cursor):
                cursor.execute("ALTER TABLE messages ADD COLUMN review_test_id INTEGER")
                conn.commit()
                self._has_review_column = True

            cursor.execute("""
                INSERT INTO messages (sender_type, sender_id, student_id, message_text, timestamp, is_read, task_image, reply_to_message_id, review_test_id)
                VALUES (?, ?, ?, ?, ?, 0, ?, ?, ?)
            """, (sender_type, sender_id, student_id, message_text, timestamp, task_image, reply_to_message_id, review_test_id))

            message_id = cursor.lastrowid
            conn.commit()
        except Exception:
            # Без отката соединение из пула осталось бы с открытой
            # транзакцией и держало бы замок записи для всех копий.
            _rollback(conn)
            raise

        return message_id

    def get_messages(self, student_id, limit=100, after_id=None):
        """
        Получение сообщений для ученика.

        Args:
            student_id: ID ученика
            limit: Максимальное количество сообщений
            after_id: если задан, вернуть только сообщения с message_id > after_id

        Returns:
            Список словарей с сообщениями
        """
        with self.read_connection() as conn:
            cursor = conn.cursor()

            has_reply = self._reply_column_exists(cursor)
            has_review = self._review_column_exists(cursor)
            review_m = (
                "m.review_test_id" if has_review else "NULL AS review_test_id"
            )
            review_plain = (
                "review_test_id" if has_review else "NULL AS review_test_id"
            )

            if after_id is None:
                # Без after_id нужны последние `limit` сообщений, а не первые:
                # иначе в длинной переписке новые сообщения никогда не подгружаются.
                if has_reply:
                    cursor.execute(f"""
                        SELECT m.message_id, m.sender_type, m.sender_id, m.student_id,
                               m.message_text, m.timestamp, m.is_read, m.task_image,
                               m.reply_to_message_id, {review_m},
                               r.message_text as reply_to_text,
                               r.sender_type as reply_to_sender_type,
                               r.task_image as reply_to_task_image
                        FROM (
                            SELECT message_id FROM messages
                            WHERE student_id = ?
                            ORDER BY timestamp DESC, message_id DESC
                            LIMIT ?
                        ) newest
                        JOIN messages m ON m.message_id = newest.message_id
                        LEFT JOIN messages r ON m.reply_to_message_id = r.message_id
                        ORDER BY m.timestamp ASC, m.message_id ASC
                    """, (student_id, limit))
                else:
                    cursor.execute(f"""
                        SELECT message_id, sender_type, sender_id, student_id,
                               message_text, timestamp, is_read, task_image,
                               {review_plain}
                        FROM (
                            SELECT message_id, sender_type, sender_id, student_id,
                                   message_text, timestamp, is_read, task_image
                            FROM messages
                            WHERE student_id = ?
                            ORDER BY timestamp DESC, message_id DESC
                            LIMIT ?
                        ) newest
                        ORDER BY timestamp ASC, message_id ASC
                    """, (student_id, limit))
            else:
                after_sql = (
                    " AND m.message_id > ?" if has_reply else " AND message_id > ?"
                )
                if has_reply:
                    cursor.execute(f"""
                        SELECT m.message_id, m.sender_type, m.sender_id, m.student_id,
                               m.message_text, m.timestamp, m.is_read, m.task_image,
                               m.reply_to_message_id, {review_m},
                               r.message_text as reply_to_text,
                               r.sender_type as reply_to_sender_type,
                               r.task_image as reply_to_task_image
                        FROM messages m
                        LEFT JOIN messages r ON m.reply_to_message_id = r.message_id
                        WHERE m.student_id = ?{after_sql}
                        ORDER BY m.timestamp ASC, m.message_id ASC
                        LIMIT ?
                    """, (student_id, int(after_id), limit))
                else:
                    cursor.execute(f"""
                        SELECT message_id, sender_type, sender_id, student_id,
                               message_text, timestamp, is_read, task_image,
                               {review_plain}
                        FROM messages
                        WHERE student_id = ?{after_sql}
                        ORDER BY timestamp ASC, message_id ASC
                        LIMIT ?
                    """, (student_id, int(after_id), limit))

            messages = _fetch_dicts(cursor)

        return messages

    def get_unread_count(self, student_id, for_student=True):
        """
        Получение количества непрочитанных сообщений.

        Args:
            student_id: ID ученика
            for_student: True - считать сообщения от учителя для ученика,
                        False - считать сообщения от ученика для учителя

        Returns:
            Количество непрочитанных сообщений
        """
        with self.read_connection() as conn:
            cursor = conn.cursor()

            if for_student:

                cursor.execute("""
                    SELECT COUNT(*) as count
                    FROM messages
                    WHERE student_id = ? AND sender_type = 'teacher' AND is_read = 0
                """, (student_id,))
            else:

                cursor.execute("""
                    SELECT COUNT(*) as count
                    FROM messages
                    WHERE student_id = ? AND sender_type = 'student' AND is_read = 0
                """, (student_id,))

            result = cursor.fetchone()
        count = int(result[0]) if result else 0

        return count

    def mark_as_read(self, message_id):
        """
        Пометить сообщение как прочитанное.

        Args:
            message_id: ID сообщения
        """
        conn = self.get_connection()
        cursor = conn.cursor()

        try:
            cursor.execute("""
                UPDATE messages
                SET is_read = 1
                WHERE message_id = ?
            """, (message_id,))

            conn.commit()
        except Exception:
            _rollback(conn)
            raise

    def mark_all_as_read(self, student_id, reader_type='student'):
        """
        Пометить все сообщения как прочитанные.

        Args:
            student_id: ID ученика
            reader_type: 'student' - ученик читает сообщения от учителя,
                        'teacher' - учитель читает сообщения от ученика
        """
        conn = self.get_connection()
        cursor = conn.cursor()

        try:
            if reader_type == 'student':

                cursor.execute("""
                    UPDATE messages
                    SET is_read = 1
                    WHERE student_id = ? AND sender_type = 'teacher' AND is_read = 0
                """, (student_id,))
            else:

                cursor.execute("""
                    UPDATE messages
                    SET is_read = 1
                    WHERE student_id = ? AND sender_type = 'student' AND is_read = 0
                """, (student_id,))

            conn.commit()
        except Exception:
            _rollback(conn)
            raise

    def get_all_student_ids_with_messages(self):
        """
        Получить список всех student_id, у которых есть сообщения.

        Returns:
            list: Список student_id
        """
        with self.read_connection() as conn:
            cursor = conn.cursor()

            cursor.execute("""
                SELECT DISTINCT student_id
                FROM messages
                ORDER BY student_id
            """)

            result = [row[0] for row in cursor.fetchall()]

        return result

    def get_chat_summary(self, student_id):
        """
        Получить сводку по чату с учеником.

        Args:
            student_id: ID ученика

        Returns:
            dict: {
                'student_id': int,
                'last_message': str,
                'last_timestamp': str,
                'last_sender_type': str,
                'unread_count': int,
                'total_messages': int
            }
        """
        with self.read_connection() as conn:
            cursor = conn.cursor()

            cursor.execute("""
                SELECT message_text, timestamp, sender_type
                FROM messages
                WHERE student_id = ?
                ORDER BY timestamp DESC, message_id DESC
                LIMIT 1
            """, (student_id,))

            last_msg = _fetch_dict(cursor)

            cursor.execute("""
                SELECT COUNT(*) as count
                FROM messages
                WHERE student_id = ? AND sender_type = 'student' AND is_read = 0
            """, (student_id,))
            unread_row = cursor.fetchone()
            unread_count = int(unread_row[0]) if unread_row else 0

            cursor.execute("""
                SELECT COUNT(*) FROM messages WHERE student_id = ?
            """, (student_id,))
            total = cursor.fetchone()[0]

        return {
            'student_id': student_id,
            'last_message': last_msg['message_text'] if last_msg else '',
            'last_timestamp': last_msg['timestamp'] if last_msg else '',
            'last_sender_type': last_msg['sender_type'] if last_msg else '',
            'unread_count': unread_count,
            'total_messages': total
        }

    def latest_message_id(self):
        """Идентификатор последнего сообщения или 0, если сообщений нет.

        Нужен экранам с автообновлением: ``MAX(message_id)`` по первичному
        ключу SQLite берёт из индекса, не читая строки. Сравнение с прошлым
        значением позволяет не пересчитывать сводки чатов каждые 5 секунд,
        пока новых сообщений нет.
        """
        with self.read_connection() as conn:
            row = conn.execute("SELECT MAX(message_id) FROM messages").fetchone()
        return int(row[0]) if row and row[0] is not None else 0

    def get_chat_summaries(self):
        """Возвращает сводки по всем чатам одним запросом.

        Это заменяет серию запросов ``get_chat_summary`` для каждого ученика
        при обновлении списка переписки.
        """
        with self.read_connection() as conn:
            cursor = conn.cursor()

            cursor.execute("""
                SELECT m.student_id,
                       COALESCE((
                           SELECT m2.message_text
                           FROM messages m2
                           WHERE m2.student_id = m.student_id
                           ORDER BY m2.timestamp DESC, m2.message_id DESC
                           LIMIT 1
                       ), '') AS last_message,
                       MAX(m.timestamp) AS last_timestamp,
                       SUM(CASE WHEN m.sender_type = 'student' AND m.is_read = 0
                                THEN 1 ELSE 0 END) AS unread_count,
                       COUNT(*) AS total_messages
                FROM messages m
                GROUP BY m.student_id
                ORDER BY last_timestamp DESC
            """)

            summaries = _fetch_dicts(cursor)
        return summaries

    def delete_message(self, message_id):
        """
        Удалить сообщение по ID.

        Args:
            message_id: ID сообщения для удаления
        """
        conn = self.get_connection()
        cursor = conn.cursor()

        try:
            cursor.execute("""
                DELETE FROM messages
                WHERE message_id = ?
            """, (message_id,))

            conn.commit()
        except Exception:
            _rollback(conn)
            raise


def insert_teacher_result_notice(
    conn,
    *,
    student_id: int,
    test_id: int,
    title: str,
    score: int,
    total: int,
    grade: int,
) -> int:
    """Пишет учителю письмо о решённом личном варианте.

    Вызывается внутри транзакции сохранения результата: письмо и запись
    теста появляются вместе. ``review_test_id`` ссылается на ``test_history``
    — по нему в «Переписке» открывается окно разбора, как из журнала.

    ``sender_type='student'`` выбран намеренно: письмо приходит в чат этого
    ученика и показывает учителю счётчик непрочитанных. В кабинете ученика
    такое письмо рисуется нейтральной заметкой (см. ``StudentChatWindow``).
    """
    title = (title or "").strip() or "Вариант учителя"
    text = f"📬 Вариант «{title}» решён: {int(score)} из {int(total)}"
    if int(grade):
        text += f", оценка {int(grade)}"
    text += "."

    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    columns = {
        str(row[1]) for row in conn.execute("PRAGMA table_info(messages)")
    }
    if "review_test_id" in columns:
        # Повторная досылка того же результата не должна плодить письма.
        row = conn.execute(
            "SELECT message_id FROM messages WHERE review_test_id = ? LIMIT 1",
            (int(test_id),),
        ).fetchone()
        if row is not None:
            return int(row[0] or 0)
    names = [
        "sender_type",
        "sender_id",
        "student_id",
        "message_text",
        "timestamp",
        "is_read",
        "task_image",
    ]
    values: list[object] = [
        "student",
        int(student_id),
        int(student_id),
        text,
        timestamp,
        0,
        None,
    ]
    if "reply_to_message_id" in columns:
        names.append("reply_to_message_id")
        values.append(None)
    if "review_test_id" in columns:
        names.append("review_test_id")
        values.append(int(test_id))
    placeholders = ", ".join("?" for _ in names)
    cursor = conn.execute(
        f"INSERT INTO messages ({', '.join(names)}) VALUES ({placeholders})",
        tuple(values),
    )
    return int(cursor.lastrowid or 0)

