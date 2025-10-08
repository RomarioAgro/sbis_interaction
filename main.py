# -*- coding: utf-8 -*-
"""
Перебирает все .dbf в указанной папке, ищет совпадения по штрихкоду
(штрихкод берём из 1-го столбца файла from_1C.txt и сравниваем с полем
BARCODE_FIELD в DBF), затем сравнивает 3-й столбец из from_1C.txt с
полем DBF_COMPARE_FIELD в DBF. Если значения отличаются — добавляем строку
"штрихкод;название артикула;значение столбца DBF_COMPARE_FIELD" в словарь
списков, где ключ — имя DBF-файла, значение — список таких строк.

⚠️ По умолчанию BARCODE_FIELD = "NN"
Если в ваших DBF штрихкод находится, например, в поле "SHKPROIZV",
а сравнивать нужно с другим полем (например, "KODSTATUS" или "OTDEL"),
ниже просто измените имена полей.

Требуется пакет dbfread: pip install dbfread
"""
from collections import defaultdict
from dbfread import DBF
from pathlib import Path
import csv
import json
from config_loader import ConfigLoader
from index_store_to_name_store import extract_sklad_dict


ENCODING_TXT = 'cp866'  # кодировка from_1C.txt (часто utf-8 или cp1251)
DBF_ENCODING = 'cp866'  # кодировка DBF (обычно cp1251)
# Поле DBF, в котором хранится штрихкод (для сопоставления с 1-м столбцом txt)
BARCODE_FIELD = 'NN'  # при необходимости: 'SHKPROIZV'
# Поле DBF, которое сравниваем с 3-м столбцом txt
DBF_COMPARE_FIELD = 'MARKTIP'


# === ВСПОМОГАТЕЛЬНАЯ ФУНКЦИЯ ДЛЯ ДЕКОДИРОВАНИЯ DBF ===
# В raw=True поля приходят как bytes для символьных/числовых типов.
# Эта функция аккуратно превращает их в str, избегая ошибок преобразования.
def _dec(v):
    if v is None:
        return ''
    if isinstance(v, (bytes, bytearray)):
        try:
            return bytes(v).decode(DBF_ENCODING, errors='ignore').strip()
        except Exception:
            return bytes(v).decode('latin-1', errors='ignore').strip()
    return str(v).strip()

def read_from_1c(f_path: Path = None):
    # === ЧТЕНИЕ from_1C.txt ===
    # Формат строк: barcode;name;value3
    # Пример: 2494874421135;CLE LBR012pk Бюст спорт.р36-40|белый|36;5408
    txt_index = {}  # barcode -> (name, value3)
    with open(f_path, 'r', encoding=ENCODING_TXT, newline='') as f:
        reader = csv.reader(f, delimiter=';')
        for row in reader:
            if not row:
                continue
            if len(row) < 3:
                # пропускаем кривые строки
                continue
            barcode = str(row[0]).strip()
            name = row[2].strip()
            value3 = str(row[1]).strip()
            if barcode:
                txt_index[barcode] = (name, value3)
    print('прочитали файл из 1С')
    return txt_index

def read_dbf(txt_index: dict = None,
             dbf_folder: Path = None,
             shops_name: dict = None):
    # === ОБРАБОТКА DBF ===
    result = defaultdict(list)  # dbf_filename -> ["barcode;name;dbf_value"]

    for dbf_path in sorted(dbf_folder.glob('*.dbf')):
        try:
            table = DBF(dbf_path, encoding=DBF_ENCODING, char_decode_errors='ignore', load=True, raw=True)
        except Exception as e:
            print(f"Не удалось открыть {dbf_path.name}: {e}")
            continue

        # Нормализуем имена полей (на всякий случай) => без пробелов в начале/конце, в верхнем регистре
        field_map = {name.strip(): name for name in table.field_names}

        if BARCODE_FIELD not in field_map:
            print(f"В {dbf_path.name} нет поля '{BARCODE_FIELD}'. Доступные поля: {table.field_names}")
            continue
        if DBF_COMPARE_FIELD not in field_map:
            print(f"В {dbf_path.name} нет поля '{DBF_COMPARE_FIELD}'. Доступные поля: {table.field_names}")
            continue

        f_barcode = field_map[BARCODE_FIELD]
        f_compare = field_map[DBF_COMPARE_FIELD]

        for rec in table:
            try:
                dbf_barcode_raw = rec.get(f_barcode)
                if dbf_barcode_raw is None:
                    continue
                dbf_barcode = _dec(dbf_barcode_raw)
                if not dbf_barcode:
                    continue

                # Есть ли такой штрихкод в from_1C.txt?
                if dbf_barcode not in txt_index:
                    continue

                txt_name, txt_value3 = txt_index[dbf_barcode]

                dbf_value_raw = rec.get(f_compare)
                dbf_value = _dec(dbf_value_raw)

                # Сравниваем 3-й столбец из TXT (txt_value3) с полем DBF_COMPARE_FIELD
                if str(txt_value3) != str(dbf_value):
                    # Берём название артикула: предпочтительно из DBF (NAIM), иначе из TXT
                    dbf_name = _dec(rec.get('NAIM'))
                    name_out = dbf_name if dbf_name else txt_name
                    line = f"{dbf_barcode};{name_out};{dbf_value}"
                    fname = shops_name.get(dbf_path.name[:2], 'unknown') + dbf_path.name[2:]
                    fname = shops_name.get(dbf_path.name[:2], 'unknown')
                    result[fname].append(line)
            except Exception as e:
                # Не валим скрипт на частных ошибках строк
                print(f"Ошибка в {dbf_path.name}: {e}")
                continue
    return result

def analysis_result_save(result: dict = None,
                         j_out: Path = None,
                         shops_name: dict = None):
    # === ВЫВОД ===
    if result:
        # Печать краткого отчёта
        total = sum(len(v) for v in result.values())
        print(f"Найдены расхождения: файлов: {len(result)}, записей: {total}")
        for fname, lines in result.items():
            print(f"\n[{fname}] {len(lines)} несовпадений:")
            for s in lines[:10]:  # первые 10 для наглядности
                print(" ", s)
        # Сохраняем полный результат в JSON
        with open(j_out, 'w', encoding='cp1251') as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        print(f"\nПолный результат сохранён в: {j_out.resolve()}")
        with open('data.txt', 'w', encoding='cp1251') as f:
            for key, value in result.items():
                for elem in value:
                    f.write(f'{key};{elem}\n')
    else:
        print("Расхождений не найдено.")


def main():
    config = ConfigLoader("config.ini")
    TXT_PATH = Path(config.get('path', 'path_txt_from_1C', as_type='str'))
    DBF_DIR = Path(config.get('path', 'path_dbf', as_type='str'))  # папка с DBF файлами
    # Файл для сохранения результата (опционально)
    JSON_OUT = Path('mismatch_by_dbf.json')
    config_shops = ConfigLoader('index_store.ini')
    dbf_file = Path(config_shops.get('path', 'file_dbf'))
    shops_dict = extract_sklad_dict(dbf_file)
    txt_index = read_from_1c(f_path=TXT_PATH)
    result = read_dbf(txt_index=txt_index, dbf_folder=DBF_DIR, shops_name=shops_dict)

    analysis_result_save(result=result, j_out=JSON_OUT, shops_name=shops_dict)


if __name__ == '__main__':
    main()