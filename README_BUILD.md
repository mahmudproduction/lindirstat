# Инструкция по сборке LinDirStat в exe файл

## Требования

- Python 3.7 или выше
- pip (менеджер пакетов Python)

## Быстрая сборка (Windows)

1. Запустите файл `build.bat` двойным кликом
2. Дождитесь завершения сборки
3. exe файл будет находиться в папке `dist/LinDirStat.exe`

## Ручная сборка

### 1. Установите зависимости

```bash
pip install -r requirements.txt
```

### 2. Запустите скрипт сборки

```bash
python build_exe.py
```

### 3. Альтернативный способ (прямой вызов PyInstaller)

```bash
pyinstaller --name=LinDirStat --onefile --windowed --icon=NixDirStat.ico --add-data="NixDirStat.ico;." --add-data="icon.png;." --add-data="ico.png;." ssh_disk_monitor.py
```

## Результат

После успешной сборки exe файл будет находиться в папке `dist/`:
- `dist/LinDirStat.exe` - исполняемый файл программы

## Примечания

- При первом запуске сборки может потребоваться время для загрузки всех зависимостей
- Размер итогового exe файла будет около 30-50 МБ (включает все необходимые библиотеки)
- Для работы программы на другом компьютере не требуется установка Python или дополнительных библиотек

## Устранение проблем

### Ошибка "PyInstaller не найден"
```bash
pip install pyinstaller
```

### Ошибка "ModuleNotFoundError"
```bash
pip install -r requirements.txt
```

### Большой размер exe файла
Это нормально, так как exe включает все необходимые библиотеки (PyQt5, paramiko и т.д.)

