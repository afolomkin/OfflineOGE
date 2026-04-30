"""Auto-split from start.py (classes: MessageManager)."""

from app._deps import *  # noqa: F401,F403
from app import _state


class MessageManager:
    """Класс для работы с системой сообщений между учителем и учениками."""

    def __init__(self, db_path):
        """Сохраняет путь к SQLite-базе и инициализирует подключение."""
        self.db_path = db_path

    def get_connection(self):
        """Получение соединения с базой данных."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def send_message(self, student_id, sender_type, message_text, sender_id=None, task_image=None, reply_to_message_id=None):
        """
        Отправка сообщения.

        Args:
            student_id: ID ученика
            sender_type: 'teacher' или 'student'
            message_text: Текст сообщения
            sender_id: ID отправителя (для ученика)
            task_image: Относительный путь к изображению задания (например, "1/1_1234567.jpg")
            reply_to_message_id: ID сообщения, на которое отвечают (опционально)

        Returns:
            ID созданного сообщения
        """
        conn = self.get_connection()
        cursor = conn.cursor()

        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")


        cursor.execute("PRAGMA table_info(messages)")
        columns = [column[1] for column in cursor.fetchall()]

        if 'reply_to_message_id' not in columns:

            cursor.execute("ALTER TABLE messages ADD COLUMN reply_to_message_id INTEGER")
            conn.commit()

        cursor.execute("""
            INSERT INTO messages (sender_type, sender_id, student_id, message_text, timestamp, is_read, task_image, reply_to_message_id)
            VALUES (?, ?, ?, ?, ?, 0, ?, ?)
        """, (sender_type, sender_id, student_id, message_text, timestamp, task_image, reply_to_message_id))

        conn.commit()
        message_id = cursor.lastrowid
        conn.close()

        return message_id

    def get_messages(self, student_id, limit=100):
        """
        Получение всех сообщений для ученика.

        Args:
            student_id: ID ученика
            limit: Максимальное количество сообщений

        Returns:
            Список словарей с сообщениями
        """
        conn = self.get_connection()
        cursor = conn.cursor()


        cursor.execute("PRAGMA table_info(messages)")
        columns = [column[1] for column in cursor.fetchall()]

        if 'reply_to_message_id' in columns:

            cursor.execute("""
                SELECT m.message_id, m.sender_type, m.sender_id, m.student_id,
                       m.message_text, m.timestamp, m.is_read, m.task_image, m.reply_to_message_id,
                       r.message_text as reply_to_text, r.sender_type as reply_to_sender_type,
                       r.task_image as reply_to_task_image
                FROM messages m
                LEFT JOIN messages r ON m.reply_to_message_id = r.message_id
                WHERE m.student_id = ?
                ORDER BY m.timestamp ASC
                LIMIT ?
            """, (student_id, limit))
        else:

            cursor.execute("""
                SELECT message_id, sender_type, sender_id, student_id,
                       message_text, timestamp, is_read, task_image
                FROM messages
                WHERE student_id = ?
                ORDER BY timestamp ASC
                LIMIT ?
            """, (student_id, limit))

        messages = [dict(row) for row in cursor.fetchall()]
        conn.close()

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
        conn = self.get_connection()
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
        count = result['count'] if result else 0
        conn.close()

        return count

    def mark_as_read(self, message_id):
        """
        Пометить сообщение как прочитанное.

        Args:
            message_id: ID сообщения
        """
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute("""
            UPDATE messages
            SET is_read = 1
            WHERE message_id = ?
        """, (message_id,))

        conn.commit()
        conn.close()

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
        conn.close()

    def get_all_student_ids_with_messages(self):
        """
        Получить список всех student_id, у которых есть сообщения.

        Returns:
            list: Список student_id
        """
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT DISTINCT student_id
            FROM messages
            ORDER BY student_id
        """)

        result = [row[0] for row in cursor.fetchall()]
        conn.close()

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
        conn = self.get_connection()
        cursor = conn.cursor()


        cursor.execute("""
            SELECT message_text, timestamp, sender_type
            FROM messages
            WHERE student_id = ?
            ORDER BY timestamp DESC
            LIMIT 1
        """, (student_id,))

        last_msg = cursor.fetchone()


        unread_count = self.get_unread_count(student_id, for_student=False)


        cursor.execute("""
            SELECT COUNT(*) FROM messages WHERE student_id = ?
        """, (student_id,))
        total = cursor.fetchone()[0]

        conn.close()

        return {
            'student_id': student_id,
            'last_message': last_msg['message_text'] if last_msg else '',
            'last_timestamp': last_msg['timestamp'] if last_msg else '',
            'last_sender_type': last_msg['sender_type'] if last_msg else '',
            'unread_count': unread_count,
            'total_messages': total
        }

    def delete_message(self, message_id):
        """
        Удалить сообщение по ID.

        Args:
            message_id: ID сообщения для удаления
        """
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute("""
            DELETE FROM messages
            WHERE message_id = ?
        """, (message_id,))

        conn.commit()
        conn.close()

