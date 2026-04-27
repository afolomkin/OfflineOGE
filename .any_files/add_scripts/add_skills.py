"""
add_skils.py - Скрипт для расчёта и заполнения микронавыков учеников

Проходит по всем решённым вариантам в statistic.txt,
рассчитывает микронавыки для каждого ученика и
записывает их в поле skills таблицы students в database.db.

Логика расчёта (из app.py update_student_skills_after_test):
- Задание решено: навык +0.2 (макс 1.0)
- Задание не решено: навык -0.2 (мин 0.0)
"""

import sqlite3
import json
import os
from collections import defaultdict

# ============================================================================
# КОНФИГУРАЦИЯ
# ============================================================================
FILEPATH = open("set.txt").read().strip()
STATISTIC_FILE = os.path.join(FILEPATH, 'variant', 'statistic.txt')
DATABASE_FILE = os.path.join(FILEPATH, 'database.db')
UCHENIKI_FILE = os.path.join(FILEPATH, 'ucheniki.txt')


# ============================================================================
# ЗАГРУЗКА ДАННЫХ
# ============================================================================

def load_statistic(filepath):
    """
    Загрузка всех записей из statistic.txt.
    Структура (индексы Python, как в app.py строка 8922):
    0: variant, 1: time, 2: date, 3-6: class/surname/name/patronymic,
    7-16: images, 17-26: answers, 27-36: task_scores (0/1),
    37: total_score, 38-47: task_times, 48: grade, 49: computer, 50: theory
    """
    records = []

    if not os.path.exists(filepath):
        print(f"❌ Файл статистики не найден: {filepath}")
        return records

    with open(filepath, 'r', encoding='cp1251', errors='ignore') as f:
        for line_num, line in enumerate(f, 1):
            line = line.strip()
            if not line or line.startswith('#'):
                continue

            parts = line.split('|')
            if len(parts) < 49:
                continue

            try:
                record = {
                    'date': parts[2].strip(),
                    'class': parts[3].strip(),
                    'surname': parts[4].strip(),
                    'name': parts[5].strip(),
                    'patronymic': parts[6].strip(),
                    # Картинки заданий: индексы 7-16
                    'images': [parts[7 + i].strip() for i in range(10)],
                    # Баллы за задания: индексы 27-36 (0 или 1)
                    'task_scores': [int(parts[27 + i].strip()) for i in range(10)],
                }

                # Теория: индекс 50 (если есть)
                if len(parts) > 50:
                    try:
                        record['theory_total'] = int(parts[50].strip())
                    except ValueError:
                        record['theory_total'] = 0
                else:
                    record['theory_total'] = 0

                records.append(record)

            except (ValueError, IndexError) as e:
                continue

    print(f"✅ Загружено {len(records)} записей из statistic.txt")
    return records


def load_student_id_mapping(filepath):
    """
    Загрузка соответствия: (class, surname, name, patronymic) -> student_id
    """
    mapping = {}

    if not os.path.exists(filepath):
        print(f"❌ Файл учеников не найден: {filepath}")
        return mapping

    with open(filepath, 'r', encoding='cp1251') as f:
        for line in f:
            parts = line.strip().split('\t')
            if len(parts) >= 7:
                class_num = parts[0].strip()
                surname = parts[1].strip()
                name = parts[2].strip()
                patronymic = parts[3].strip()
                try:
                    student_id = int(parts[6].strip())
                    key = (class_num, surname, name, patronymic)
                    mapping[key] = student_id
                except ValueError:
                    continue

    print(f"✅ Загружено {len(mapping)} учеников из ucheniki.txt")
    return mapping


def get_task_skills_from_db(db_path):
    """
    Загрузка всех связей задание-навык из базы данных.
    Возвращает: {task_id: [(skill_id, weight, priority), ...]}
    где task_id = "task_number/filename"
    """
    task_skills = defaultdict(list)

    if not os.path.exists(db_path):
        print(f"❌ База данных не найдена: {db_path}")
        return task_skills

    try:
        conn = sqlite3.connect(db_path)
        c = conn.cursor()

        c.execute("""
            SELECT ts.task_id, ts.skill_id, ts.weight, s.priority
            FROM task_skills ts
            JOIN skills s ON ts.skill_id = s.skill_id
        """)

        for row in c.fetchall():
            task_id, skill_id, weight, priority = row
            task_skills[task_id].append({
                'skill_id': str(skill_id),
                'weight': weight,
                'priority': priority
            })

        conn.close()
        print(f"✅ Загружены навыки для {len(task_skills)} заданий из database.db")

    except Exception as e:
        print(f"❌ Ошибка загрузки навыков из БД: {e}")

    return task_skills


# ============================================================================
# РАСЧЁТ НАВЫКОВ
# ============================================================================

def calculate_skills_for_test(task_scores, images, task_skills_db, current_skills, theory_total=0):
    """
    Расчёт изменений навыков за один тест.

    Аргументы:
    - task_scores: список из 10 элементов (0 или 1)
    - images: список из 10 имён файлов заданий
    - task_skills_db: словарь {task_id: [skill_info, ...]}
    - current_skills: текущие навыки ученика {skill_id: value}
    - theory_total: сколько раз использовалась теория (если > 0, первые theory_total решённых заданий считаем с теорией)

    Возвращает: обновлённые current_skills
    """
    new_skills = current_skills.copy()
    solved_count = 0  # Счётчик решённых заданий для распределения теории

    for i in range(10):
        is_solved = task_scores[i] == 1
        filename = images[i]
        task_num = i + 1
        task_id = f"{task_num}/{filename}"

        # Получаем навыки для этого задания
        if task_id not in task_skills_db:
            continue

        skills_in_task = task_skills_db[task_id]

        if is_solved:
            solved_count += 1
            # Определяем, использовалась ли теория
            # Если theory_total > 0 и мы ещё не исчерпали его, считаем что теория использовалась
            used_theory = theory_total > 0 and solved_count <= theory_total

            for skill_info in skills_in_task:
                skill_id = skill_info['skill_id']
                current_value = new_skills.get(skill_id, 0.0)

                if used_theory:
                    # Решил С теорией: +0.15
                    new_value = min(1.0, current_value + 0.15)
                else:
                    # Решил БЕЗ теории: +0.2
                    new_value = min(1.0, current_value + 0.2)

                new_skills[skill_id] = round(new_value, 2)
        else:
            # Не решил: -0.2
            for skill_info in skills_in_task:
                skill_id = skill_info['skill_id']
                current_value = new_skills.get(skill_id, 0.0)
                new_value = max(0.0, current_value - 0.2)
                new_skills[skill_id] = round(new_value, 2)

    return new_skills


def process_all_students(statistic_records, student_mapping, task_skills_db, db_path):
    """
    Обработка всех учеников и запись навыков в базу.
    """
    # Группируем тесты по ученику
    student_tests = defaultdict(list)
    for record in statistic_records:
        student_key = (record['class'], record['surname'], record['name'], record['patronymic'])
        student_tests[student_key].append(record)

    updated_count = 0
    not_found_count = 0
    error_count = 0

    print(f"\n🔍 Найдено уникальных учеников в statistic.txt: {len(student_tests)}")
    print("=" * 60)

    # Подключаемся к базе для записи
    try:
        conn = sqlite3.connect(db_path)
        c = conn.cursor()
    except Exception as e:
        print(f"❌ Ошибка подключения к базе данных: {e}")
        return

    for student_key, tests in sorted(student_tests.items()):
        class_num, surname, name, patronymic = student_key
        student_id = student_mapping.get(student_key)

        if student_id is None:
            # ID не найден — выводим в консоль и продолжаем
            print(f"⚠️ ID НЕ НАЙДЕН: {class_num} | {surname} {name} {patronymic}")
            not_found_count += 1
            continue

        # Сортируем тесты по дате
        sorted_tests = sorted(tests, key=lambda x: x['date'])

        # Последовательно рассчитываем навыки
        current_skills = {}

        for test in sorted_tests:
            current_skills = calculate_skills_for_test(
                test['task_scores'],
                test['images'],
                task_skills_db,
                current_skills,
                test.get('theory_total', 0)
            )

        # Записываем в базу
        try:
            # Проверяем, существует ли ученик
            c.execute("SELECT id FROM students WHERE id = ?", (student_id,))
            if c.fetchone():
                # Обновляем
                skills_json = json.dumps(current_skills, ensure_ascii=False)
                c.execute("UPDATE students SET skills = ? WHERE id = ?", (skills_json, student_id))
                updated_count += 1
                print(f"✅ Обновлён: {class_num} | {surname} {name} {patronymic} (ID={student_id}) | Навыков: {len(current_skills)}")
            else:
                # Вставляем нового
                skills_json = json.dumps(current_skills, ensure_ascii=False)
                c.execute(
                    "INSERT INTO students (id, lname, fname, och, avg, level, skills) VALUES (?, ?, ?, ?, 0, 0, ?)",
                    (student_id, surname, name, patronymic, skills_json)
                )
                updated_count += 1
                print(f"✅ Добавлен: {class_num} | {surname} {name} {patronymic} (ID={student_id}) | Навыков: {len(current_skills)}")

        except Exception as e:
            print(f"❌ Ошибка записи в БД для {surname} {name}: {e}")
            error_count += 1

    conn.commit()
    conn.close()

    print("\n" + "=" * 60)
    print("📊 ИТОГИ:")
    print(f"  ✅ Обновлено/добавлено учеников: {updated_count}")
    print(f"  ⚠️ Не найдено ID: {not_found_count}")
    print(f"  ❌ Ошибок записи: {error_count}")
    print("=" * 60)


# ============================================================================
# ОСНОВНАЯ ФУНКЦИЯ
# ============================================================================

def main():
    print("=" * 60)
    print("🔍 РАСЧЁТ И ЗАПОЛНЕНИЕ МИКРОНАВЫКОВ")
    print("=" * 60)
    print(f"Путь к данным: {FILEPATH}")
    print()

    # 1. Загружаем данные
    print("📥 Шаг 1: Загрузка данных...")
    statistic_records = load_statistic(STATISTIC_FILE)
    student_mapping = load_student_id_mapping(UCHENIKI_FILE)
    task_skills_db = get_task_skills_from_db(DATABASE_FILE)
    print()

    if not statistic_records:
        print("❌ Нет данных для обработки. Проверьте файл statistic.txt")
        return

    # 2. Рассчитываем и записываем навыки
    print("⚙️ Шаг 2: Расчёт и запись навыков...")
    process_all_students(statistic_records, student_mapping, task_skills_db, DATABASE_FILE)
    print()
    print("✨ ГОТОВО!")


if __name__ == "__main__":
    main()
