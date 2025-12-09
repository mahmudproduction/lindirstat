@echo off
chcp 65001 >nul
echo ========================================
echo Сборка LinDirStat в exe файл
echo ========================================
echo.

REM Проверяем наличие Python
python --version >nul 2>&1
if errorlevel 1 (
    echo ОШИБКА: Python не найден! Установите Python и добавьте его в PATH.
    pause
    exit /b 1
)

REM Проверяем наличие PyInstaller
python -c "import PyInstaller" >nul 2>&1
if errorlevel 1 (
    echo PyInstaller не найден. Устанавливаем...
    pip install pyinstaller
)

echo.
echo Устанавливаем зависимости...
pip install -r requirements.txt

echo.
echo Начинаем сборку...
echo.

python build_exe.py

echo.
echo ========================================
echo Сборка завершена!
echo exe файл находится в папке: dist\LinDirStat.exe
echo ========================================
pause

