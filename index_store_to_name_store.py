"""
читаем файл дбф с индексами и названиями магазинов, получаем словарь
{
"индекс магазина": "название магазина"
}
"""
import struct
import json
from config_loader import ConfigLoader
from pathlib import Path


def read_dbf(file_path):
    """Читает DBF-файл и возвращает список записей (dict)."""
    with open(file_path, 'rb') as f:
        header_bytes = f.read(32)
        num_records = struct.unpack('<I', header_bytes[4:8])[0]
        header_len = struct.unpack('<H', header_bytes[8:10])[0]
        record_len = struct.unpack('<H', header_bytes[10:12])[0]

        # Определяем поля
        num_fields = (header_len - 33) // 32
        fields = []
        for _ in range(num_fields):
            field_desc = f.read(32)
            name = field_desc[:11].split(b'\x00', 1)[0].decode('ascii', errors='ignore')
            field_type = field_desc[11:12].decode('ascii', errors='ignore')
            length = field_desc[16]
            fields.append((name, field_type, length))

        f.read(1)  # Пропустить терминатор заголовка

        # Читаем записи
        records = []
        for _ in range(num_records):
            raw_record = f.read(record_len)
            if not raw_record or raw_record[0:1] == b'*':  # удалённые
                continue
            pos = 1
            record = {}
            for name, ftype, flen in fields:
                value = raw_record[pos:pos+flen].decode('cp866', errors='ignore').strip()
                record[name] = value
                pos += flen
            records.append(record)

    return records


def extract_sklad_dict(dbf_path, output_path="shops.json", sort_keys=True):
    """Создаёт словарь {SKLKOD: SKLADNAIM}, сортирует и сохраняет в JSON."""
    records = read_dbf(dbf_path)

    # Основной словарь
    result = {r["SKLKOD"]: r["SKLADNAIM"] for r in records if r.get("SKLKOD")}

    # Сортировка по ключам, если указано
    if sort_keys:
        result = dict(sorted(result.items(), key=lambda x: x[0]))

    # Сохраняем результат
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=4)

    print(f"✅ Словарь сохранён в {output_path}. Найдено записей: {len(result)}")
    return result


if __name__ == "__main__":
    # Укажите путь к DBF-файлу
    # dbf_file = "ORG_SHOP.DBF"
    config = ConfigLoader('index_store.ini')
    dbf_file = Path(config.get('path', 'file_dbf'))
    # Сохраняем отсортированный словарь
    extract_sklad_dict(dbf_file)
