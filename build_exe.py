#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Скрипт для сборки exe файла LinDirStat
"""

import PyInstaller.__main__
import os
import sys

# Определяем пути
script_dir = os.path.dirname(os.path.abspath(__file__))
script_path = os.path.join(script_dir, 'ssh_disk_monitor.py')
icon_path = os.path.join(script_dir, 'NixDirStat.ico')

# Проверяем наличие основного скрипта
if not os.path.exists(script_path):
    print(f"ОШИБКА: Файл {script_path} не найден!")
    sys.exit(1)

# Проверяем наличие иконки
if not os.path.exists(icon_path):
    print(f"Предупреждение: Иконка {icon_path} не найдена. Используется стандартная иконка.")
    icon_path = None
else:
    print(f"Используется иконка: {icon_path}")

# Параметры для PyInstaller
args = [
    script_path,
    '--name=LinDirStat',
    '--onefile',  # Создать один exe файл
    '--windowed',  # Без консоли (GUI приложение)
    '--clean',  # Очистить кеш перед сборкой
    '--noconfirm',  # Не спрашивать подтверждение
]

# Добавляем иконку если она есть
if icon_path:
    args.append(f'--icon={icon_path}')

# Добавляем дополнительные файлы (иконки)
# Используем правильный разделитель для Windows (;) и Linux/Mac (:)
separator = ';' if sys.platform == 'win32' else ':'

if os.path.exists(os.path.join(script_dir, 'NixDirStat.ico')):
    args.append(f'--add-data={os.path.join(script_dir, "NixDirStat.ico")}{separator}.')
if os.path.exists(os.path.join(script_dir, 'icon.png')):
    args.append(f'--add-data={os.path.join(script_dir, "icon.png")}{separator}.')
if os.path.exists(os.path.join(script_dir, 'ico.png')):
    args.append(f'--add-data={os.path.join(script_dir, "ico.png")}{separator}.')

# Добавляем скрытые импорты, которые могут понадобиться
args.extend([
    '--hidden-import=PyQt5.QtCore',
    '--hidden-import=PyQt5.QtGui',
    '--hidden-import=PyQt5.QtWidgets',
    '--hidden-import=paramiko',
])

print("Начинаем сборку exe файла...")
print(f"Команда: pyinstaller {' '.join(args)}")
print()

# Запускаем PyInstaller
PyInstaller.__main__.run(args)

print()
print("Сборка завершена!")
print("exe файл находится в папке: dist/LinDirStat.exe")

