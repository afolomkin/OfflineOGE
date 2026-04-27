"""
Скрипт для расшифровки и зашифровки файла Otvet.txt
"""

from cryptography.fernet import Fernet
import os

# Пути и ключ
filepath = open("set.txt").read().strip()
key_file = filepath + "/key.key"
otvet_file = filepath + "/otvety/Otvet.txt"


def load_key():
    """Загружает ключ шифрования."""
    with open(key_file, "rb") as f:
        return f.read()


def decrypt_file():
    """Расшифровывает Otvet.txt на месте."""
    print("\n🔓 РАСШИФРОВКА ФАЙЛА Otvet.txt")
    print("=" * 60)

    if not os.path.exists(otvet_file):
        print(f"❌ Файл не найден: {otvet_file}")
        return

    try:
        key = load_key()
        f = Fernet(key)

        with open(otvet_file, "rb") as file:
            encrypted_data = file.read()

        decrypted_text = f.decrypt(encrypted_data).decode("cp1251")

        with open(otvet_file, "w", encoding="cp1251") as file:
            file.write(decrypted_text)

        lines = decrypted_text.splitlines()
        print(f"✓ Файл успешно расшифрован!")
        print(f"✓ Строк: {len(lines)}")
        print(f"✓ Файл: {otvet_file}")

        # Показываем первые 5 строк для примера
        print(f"\n📄 Первые 5 строк:")
        for i, line in enumerate(lines[:5], 1):
            print(f"   {i}: {line}")

    except Exception as e:
        print(f"❌ Ошибка расшифровки: {e}")


def encrypt_file():
    """Зашифровывает Otvet.txt на месте."""
    print("\n🔐 ЗАШИФРОВКА ФАЙЛА Otvet.txt")
    print("=" * 60)

    if not os.path.exists(otvet_file):
        print(f"❌ Файл не найден: {otvet_file}")
        return

    try:
        confirm = input("⚠ Вы уверены, что хотите зашифровать файл? (да/нет): ").strip().lower()
        if confirm not in ["да", "yes", "д", "y"]:
            print("❌ Отменено пользователем")
            return

        key = load_key()
        f = Fernet(key)

        with open(otvet_file, "r", encoding="cp1251") as file:
            decrypted_text = file.read()

        encrypted_data = f.encrypt(decrypted_text.encode("cp1251"))

        with open(otvet_file, "wb") as file:
            file.write(encrypted_data)

        print(f"✓ Файл успешно зашифрован!")
        print(f"✓ Файл: {otvet_file}")

    except Exception as e:
        print(f"❌ Ошибка зашифровки: {e}")


def main():
    print("\n" + "=" * 60)
    print("   УПРАВЛЕНИЕ ФАЙЛОМ Otvet.txt")
    print("=" * 60)
    print("\n1 - Расшифровать Otvet.txt")
    print("2 - Зашифровать Otvet.txt")
    print("0 - Выход")

    while True:
        choice = input("\nВыберите действие: ").strip()

        if choice == "1":
            decrypt_file()
            break
        elif choice == "2":
            encrypt_file()
            break
        elif choice == "0":
            print("👋 Выход")
            return
        else:
            print("❌ Неверный выбор, попробуйте снова")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n👋 Прервано пользователем")
    except Exception as e:
        print(f"\n❌ Ошибка: {e}")
        import traceback
        traceback.print_exc()
