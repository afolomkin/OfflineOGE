"""
Скрипт для поиска заданий с одинаковыми названиями картинок, но разными ответами.
Такие дубликаты приводят к тому, что ученик решает задание верно, но балл не засчитывается.
"""

from collections import defaultdict
import os
import sqlite3

REPO_ROOT = os.path.join(os.path.dirname(__file__), "..")
filepath = os.path.join(REPO_ROOT, open(os.path.join(REPO_ROOT, "set.txt")).read().strip())
db_file = os.path.join(filepath, "database.db")


def load_tasks():
    """Читает задания из database.db tasks."""
    conn = sqlite3.connect(db_file)
    try:
        return conn.execute(
            "SELECT image_path, answer, level FROM tasks ORDER BY id"
        ).fetchall()
    finally:
        conn.close()


def find_duplicate_images():
    """
    Находит картинки с одинаковыми названиями, но разными ответами.
    
    Формат строки в tasks:
    image_path, answer, level
    """
    print("=" * 80)
    print("ПОИСК ДУБЛИКАТОВ В database.db tasks")
    print("=" * 80)
    print("\nЗагружаю таблицу tasks...")
    
    tasks = load_tasks()
    
    if not tasks:
        print("❌ Не удалось загрузить tasks")
        return

    print(f"✓ Загружено {len(tasks)} строк из database.db")
    
    # Словарь: название_картинки -> список записей
    image_tasks = defaultdict(list)
    
    for line_num, (image_path, answer, level) in enumerate(tasks, 1):
        image_name = os.path.basename(image_path)
        image_tasks[image_name].append({
            'line_num': line_num,
            'answer': answer,
            'level': level,
            'full_line': f"{image_path} {answer} {level}"
        })
    
    # Находим только проблемные дубликаты (где одинаковые картинки, но разные ответы)
    problematic_duplicates = {}
    
    for image_name, tasks in image_tasks.items():
        if len(tasks) > 1:  # Это дубликат картинки
            answers = set(task['answer'] for task in tasks)
            if len(answers) > 1:  # Есть разные ответы - это проблема!
                problematic_duplicates[image_name] = tasks
    
    if not problematic_duplicates:
        print("\n✓ Отлично! Дубликатов с разными ответами не найдено!")
        return
    
    print(f"\n{'=' * 80}")
    print(f"⚠ НАЙДЕНО ПРОБЛЕМНЫХ ДУБЛИКАТОВ: {len(problematic_duplicates)}")
    print(f"   (одинаковые картинки, но разные ответы)")
    print(f"{'=' * 80}\n")
    
    # Выводим детали по каждому дубликату
    for idx, (image_name, tasks) in enumerate(problematic_duplicates.items(), 1):
        print(f"{'─' * 80}")
        print(f"📄 ДУБЛИКАТ #{idx}")
        print(f"{'─' * 80}")
        print(f"   Картинка: {image_name}")
        print(f"   Количество повторений: {len(tasks)}")
        print(f"   Разных ответов: {len(set(t['answer'] for t in tasks))}")
        print(f"\n   Все варианты:")
        
        for task in tasks:
            print(f"   ├─ Строка {task['line_num']:3d} | "
                  f"ОТВЕТ: {task['answer']} | "
                  f"Уровень: {task['level']}")
        
        print()
    
    # Итоговая статистика
    print(f"{'=' * 80}")
    print(f"ИТОГО проблемных дубликатов: {len(problematic_duplicates)}")
    print(f"{'=' * 80}\n")
    
    # Сохраняем отчет в файл
    report_file = filepath + "\\duplicate_report.txt"
    try:
        with open(report_file, "w", encoding="utf-8") as f:
            f.write("ОТЧЕТ О ДУБЛИКАТАХ В database.db tasks\n")
            f.write(f"Дата формирования: {__import__('datetime').datetime.now().strftime('%d.%m.%Y %H:%M:%S')}\n")
            f.write(f"Всего строк в tasks: {len(tasks)}\n")
            f.write(f"Найдено проблемных дубликатов: {len(problematic_duplicates)}\n")
            f.write(f"{'=' * 80}\n\n")
            
            for idx, (image_name, tasks) in enumerate(problematic_duplicates.items(), 1):
                f.write(f"ДУБЛИКАТ #{idx}\n")
                f.write(f"Картинка: {image_name}\n")
                f.write(f"Количество повторений: {len(tasks)}\n")
                f.write(f"Разных ответов: {len(set(t['answer'] for t in tasks))}\n")
                f.write(f"Варианты:\n")
                
                for task in tasks:
                    f.write(f"  Строка {task['line_num']:3d} | "
                           f"ОТВЕТ: {task['answer']} | "
                           f"Уровень: {task['level']}\n")
                
                f.write("\n")
        
        print(f"✓ Подробный отчет сохранен в файл: {report_file}")
    except Exception as e:
        print(f"❌ Ошибка сохранения отчета: {e}")
    
    return problematic_duplicates


if __name__ == "__main__":
    try:
        result = find_duplicate_images()
        if result:
            print("\n🔍 Рекомендуется проверить и удалить дубликаты с разными ответами.")
    except Exception as e:
        print(f"\n❌ Произошла ошибка: {e}")
        import traceback
        traceback.print_exc()
