#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
LinDirStat - Графическое приложение для мониторинга дисков через SSH
"""

import sys
import os
import re
import json
import traceback
import paramiko
from PyQt5.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, 
                             QHBoxLayout, QLabel, QLineEdit, QPushButton, 
                             QTreeWidget, QTreeWidgetItem, QTextEdit, 
                             QGroupBox, QMessageBox, QProgressBar, QHeaderView,
                             QSplitter, QMenu)
from PyQt5.QtCore import Qt, QThread, pyqtSignal
from PyQt5.QtGui import QFont, QColor, QClipboard, QIcon


class SSHConnectionThread(QThread):
    """Поток для выполнения SSH команд в фоновом режиме"""
    finished = pyqtSignal(dict, object)  # Добавляем SSH клиент в результат
    error = pyqtSignal(str)
    progress = pyqtSignal(str)
    
    def __init__(self, host, port, username, password=None, key_file=None):
        super().__init__()
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.key_file = key_file
        
    def run(self):
        ssh = None
        try:
            self.progress.emit("Подключение к серверу...")
            ssh = paramiko.SSHClient()
            ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
            
            # Подключение
            if self.key_file:
                ssh.connect(self.host, port=self.port, username=self.username, 
                          key_filename=self.key_file, timeout=10)
            else:
                ssh.connect(self.host, port=self.port, username=self.username, 
                          password=self.password, timeout=10)
            
            self.progress.emit("Получение информации о дисках...")
            
            # Получаем информацию о дисках
            disk_info = {}
            
            # Команда df -h для информации о файловых системах
            stdin, stdout, stderr = ssh.exec_command('df -h')
            df_output = stdout.read().decode('utf-8')
            disk_info['df'] = df_output
            
            # Команда lsblk в JSON формате для удобного парсинга иерархии
            stdin, stdout, stderr = ssh.exec_command('lsblk -b -o NAME,SIZE,TYPE,MOUNTPOINT,FSTYPE,MODEL,SERIAL -J')
            lsblk_json = stdout.read().decode('utf-8')
            disk_info['lsblk_json'] = lsblk_json
            
            # Команда lsblk для текстового вывода (для детальной информации)
            stdin, stdout, stderr = ssh.exec_command('lsblk -o NAME,SIZE,TYPE,MOUNTPOINT,FSTYPE')
            lsblk_output = stdout.read().decode('utf-8')
            disk_info['lsblk'] = lsblk_output
            
            # Команда для получения информации о всех дисках
            stdin, stdout, stderr = ssh.exec_command('lsblk -d -o NAME,SIZE,TYPE,MODEL,SERIAL')
            disk_devices = stdout.read().decode('utf-8')
            disk_info['devices'] = disk_devices
            
            self.progress.emit("Данные получены успешно!")
            self.finished.emit(disk_info, ssh)  # Возвращаем SSH клиент
            
        except paramiko.AuthenticationException:
            if ssh:
                ssh.close()
            self.error.emit("Ошибка аутентификации. Проверьте логин и пароль.")
        except paramiko.SSHException as e:
            if ssh:
                ssh.close()
            self.error.emit(f"Ошибка SSH: {str(e)}")
        except Exception as e:
            if ssh:
                ssh.close()
            self.error.emit(f"Ошибка подключения: {str(e)}")


class SSHListFilesThread(QThread):
    """Поток для получения списка файлов через SSH"""
    finished = pyqtSignal(list)
    error = pyqtSignal(str)
    
    def __init__(self, ssh_client, path):
        super().__init__()
        self.ssh_client = ssh_client
        self.path = path
        
    def run(self):
        try:
            # Используем ls -la для получения детальной информации
            stdin, stdout, stderr = self.ssh_client.exec_command(f'ls -la "{self.path}" 2>&1')
            output = stdout.read().decode('utf-8')
            error_output = stderr.read().decode('utf-8')
            
            # Проверяем на ошибки
            if error_output:
                if 'Permission denied' in error_output or 'permission denied' in error_output.lower():
                    self.error.emit("Нет доступа к этой директории")
                    return
                elif 'No such file' in error_output or 'not found' in error_output.lower():
                    self.error.emit("Директория не найдена")
                    return
                else:
                    self.error.emit(f"Ошибка: {error_output.strip()}")
                    return
            
            # Проверяем, если вывод пустой или содержит ошибку
            if not output.strip():
                self.error.emit("Директория пуста или недоступна")
                return
            
            files = []
            lines = output.strip().split('\n')
            
            # Проверяем, если первая строка содержит ошибку
            if lines and ('cannot' in lines[0].lower() or 'error' in lines[0].lower()):
                self.error.emit(f"Ошибка: {lines[0]}")
                return
            
            # Пропускаем первую строку (итого) если она есть
            start_idx = 0
            if lines and 'total' in lines[0].lower():
                start_idx = 1
            
            for line in lines[start_idx:]:
                if not line.strip():
                    continue
                    
                parts = line.split()
                if len(parts) >= 9:
                    permissions = parts[0]
                    size = parts[4]
                    name = ' '.join(parts[8:])
                    
                    # Пропускаем . и ..
                    if name in ['.', '..']:
                        continue
                    
                    is_dir = permissions.startswith('d')
                    full_path = os.path.join(self.path, name).replace('\\', '/')
                    
                    files.append({
                        'name': name,
                        'path': full_path,
                        'is_dir': is_dir,
                        'size': size,
                        'permissions': permissions
                    })
            
            self.finished.emit(files)
            
        except Exception as e:
            self.error.emit(f"Ошибка получения списка файлов: {str(e)}")


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("LinDirStat - Мониторинг дисков через SSH")
        self.setGeometry(100, 100, 1200, 800)
        
        # Устанавливаем иконку приложения
        try:
            icon_path = self.get_icon_path()
            if icon_path and os.path.exists(icon_path):
                self.setWindowIcon(QIcon(icon_path))
        except Exception as e:
            # Игнорируем ошибки с иконкой
            pass
        
        # Центральный виджет
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        
        # Основной layout
        main_layout = QVBoxLayout()
        central_widget.setLayout(main_layout)
        
        # Группа для подключения
        connection_group = QGroupBox("Подключение SSH")
        connection_layout = QVBoxLayout()
        
        # Поля для подключения
        host_layout = QHBoxLayout()
        host_layout.addWidget(QLabel("Хост:"))
        self.host_input = QLineEdit()
        self.host_input.setPlaceholderText("192.168.1.100 или example.com")
        host_layout.addWidget(self.host_input)
        connection_layout.addLayout(host_layout)
        
        port_layout = QHBoxLayout()
        port_layout.addWidget(QLabel("Порт:"))
        self.port_input = QLineEdit()
        self.port_input.setText("22")
        self.port_input.setMaximumWidth(100)
        port_layout.addWidget(self.port_input)
        port_layout.addStretch()
        connection_layout.addLayout(port_layout)
        
        username_layout = QHBoxLayout()
        username_layout.addWidget(QLabel("Пользователь:"))
        self.username_input = QLineEdit()
        self.username_input.setPlaceholderText("ubuntu")
        username_layout.addWidget(self.username_input)
        connection_layout.addLayout(username_layout)
        
        password_layout = QHBoxLayout()
        password_layout.addWidget(QLabel("Пароль:"))
        self.password_input = QLineEdit()
        self.password_input.setEchoMode(QLineEdit.Password)
        self.password_input.setPlaceholderText("Введите пароль")
        password_layout.addWidget(self.password_input)
        connection_layout.addLayout(password_layout)
        
        key_layout = QHBoxLayout()
        key_layout.addWidget(QLabel("Путь к ключу (опционально):"))
        self.key_input = QLineEdit()
        self.key_input.setPlaceholderText("C:/path/to/key.pem")
        key_layout.addWidget(self.key_input)
        connection_layout.addLayout(key_layout)
        
        # Кнопки
        button_layout = QHBoxLayout()
        self.connect_button = QPushButton("Подключиться")
        self.connect_button.clicked.connect(self.connect_ssh)
        self.connect_button.setStyleSheet("""
            QPushButton {
                background-color: #4CAF50;
                color: white;
                padding: 8px;
                border-radius: 4px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #45a049;
            }
        """)
        button_layout.addWidget(self.connect_button)
        
        self.disconnect_button = QPushButton("Отключиться")
        self.disconnect_button.clicked.connect(self.disconnect_ssh)
        self.disconnect_button.setEnabled(False)
        button_layout.addWidget(self.disconnect_button)
        
        self.refresh_button = QPushButton("Обновить")
        self.refresh_button.clicked.connect(self.refresh_data)
        self.refresh_button.setEnabled(False)
        self.refresh_button.setStyleSheet("""
            QPushButton {
                background-color: #2196F3;
                color: white;
                padding: 8px;
                border-radius: 4px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #1976D2;
            }
            QPushButton:disabled {
                background-color: #cccccc;
                color: #666666;
            }
        """)
        button_layout.addWidget(self.refresh_button)
        button_layout.addStretch()
        
        connection_layout.addLayout(button_layout)
        
        # Прогресс бар
        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        connection_layout.addWidget(self.progress_bar)
        
        # Статус
        self.status_label = QLabel("Готов к подключению")
        self.status_label.setStyleSheet("color: gray;")
        connection_layout.addWidget(self.status_label)
        
        connection_group.setLayout(connection_layout)
        main_layout.addWidget(connection_group)
        
        # Создаем вертикальный splitter для детальной информации сверху и дерева снизу
        main_splitter = QSplitter(Qt.Vertical)
        main_splitter.setChildrenCollapsible(True)  # Позволяем скрывать панели
        main_splitter.setHandleWidth(5)  # Увеличиваем ширину разделителя для удобства
        main_layout.addWidget(main_splitter, 1)  # Добавляем stretch factor = 1
        
        # Детальная информация (сверху, скрываемая)
        info_group = QGroupBox("Детальная информация о дисках")
        info_layout = QVBoxLayout()
        info_layout.setContentsMargins(5, 5, 5, 5)
        info_layout.setSpacing(5)
        
        # Кнопка для скрытия/показа панели
        info_header_layout = QHBoxLayout()
        toggle_info_button = QPushButton("▼ Скрыть")
        toggle_info_button.setMaximumWidth(100)
        toggle_info_button.clicked.connect(self.toggle_info_panel)
        info_header_layout.addWidget(toggle_info_button)
        info_header_layout.addStretch()
        info_layout.addLayout(info_header_layout)
        
        self.info_text = QTextEdit()
        self.info_text.setReadOnly(True)
        self.info_text.setFont(QFont("Courier", 9))
        info_layout.addWidget(self.info_text, 1)  # Добавляем stretch factor
        
        info_group.setLayout(info_layout)
        main_splitter.addWidget(info_group)
        self.info_panel = info_group
        self.toggle_info_button = toggle_info_button
        
        # Древовидная структура для отображения дисков и разделов (снизу)
        tree_group = QGroupBox("Физические диски и разделы")
        tree_layout = QVBoxLayout()
        tree_layout.setContentsMargins(5, 5, 5, 5)
        tree_layout.setSpacing(5)
        
        self.tree = QTreeWidget()
        self.tree.setColumnCount(7)
        self.tree.setHeaderLabels([
            "Устройство", "Размер", "Использовано", 
            "Доступно", "Использовано %", "Монтирование", "Инфо"
        ])
        self.tree.header().setStretchLastSection(True)
        self.tree.setAlternatingRowColors(True)
        self.tree.setRootIsDecorated(True)
        self.tree.setItemsExpandable(True)
        self.tree.expandAll()
        self.tree.itemExpanded.connect(self.on_item_expanded)
        self.tree.itemCollapsed.connect(self.on_item_collapsed)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self.show_context_menu)
        tree_layout.addWidget(self.tree, 1)  # Добавляем stretch factor
        
        tree_group.setLayout(tree_layout)
        main_splitter.addWidget(tree_group)
        
        # Устанавливаем пропорции (30% информация, 70% дерево)
        main_splitter.setStretchFactor(0, 1)
        main_splitter.setStretchFactor(1, 3)
        
        # Устанавливаем начальные размеры
        main_splitter.setSizes([200, 600])
        
        self.ssh_thread = None
        self.ssh_client = None
        self.file_thread = None
        self.info_panel_visible = True
    
    def get_icon_path(self):
        """Получение пути к иконке приложения"""
        # Пробуем разные варианты иконок
        icon_files = ['NixDirStat.ico', 'icon.png', 'ico.png']
        
        if getattr(sys, 'frozen', False):
            # Если запущено из exe
            # Сначала проверяем в директории exe файла
            exe_dir = os.path.dirname(sys.executable)
            for icon_file in icon_files:
                icon_path = os.path.join(exe_dir, icon_file)
                if os.path.exists(icon_path):
                    return icon_path
            
            # Затем проверяем в sys._MEIPASS (временная папка распаковки)
            base_path = sys._MEIPASS
            for icon_file in icon_files:
                icon_path = os.path.join(base_path, icon_file)
                if os.path.exists(icon_path):
                    return icon_path
        else:
            # Если запущено из скрипта
            base_path = os.path.dirname(os.path.abspath(__file__))
            for icon_file in icon_files:
                icon_path = os.path.join(base_path, icon_file)
                if os.path.exists(icon_path):
                    return icon_path
        
        return None
        
    def connect_ssh(self):
        """Подключение к SSH серверу"""
        host = self.host_input.text().strip()
        port = self.port_input.text().strip() or "22"
        username = self.username_input.text().strip()
        password = self.password_input.text() if self.password_input.text() else None
        key_file = self.key_input.text().strip() if self.key_input.text().strip() else None
        
        if not host or not username:
            QMessageBox.warning(self, "Ошибка", "Заполните поля Хост и Пользователь")
            return
        
        try:
            port = int(port)
        except ValueError:
            QMessageBox.warning(self, "Ошибка", "Порт должен быть числом")
            return
        
        if not password and not key_file:
            QMessageBox.warning(self, "Ошибка", "Укажите пароль или путь к ключу")
            return
        
        # Блокируем кнопки
        self.connect_button.setEnabled(False)
        self.refresh_button.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 0)  # Неопределенный прогресс
        self.status_label.setText("Подключение...")
        self.status_label.setStyleSheet("color: blue;")
        
        # Запускаем поток
        self.ssh_thread = SSHConnectionThread(host, port, username, password, key_file)
        self.ssh_thread.finished.connect(self.on_connection_success)
        self.ssh_thread.error.connect(self.on_connection_error)
        self.ssh_thread.progress.connect(self.on_progress)
        self.ssh_thread.start()
        
    def disconnect_ssh(self):
        """Отключение от SSH"""
        if self.ssh_thread and self.ssh_thread.isRunning():
            self.ssh_thread.terminate()
            self.ssh_thread.wait()
        
        if self.file_thread and self.file_thread.isRunning():
            self.file_thread.terminate()
            self.file_thread.wait()
        
        if self.ssh_client:
            self.ssh_client.close()
            self.ssh_client = None
        
        self.connect_button.setEnabled(True)
        self.disconnect_button.setEnabled(False)
        self.refresh_button.setEnabled(False)
        self.progress_bar.setVisible(False)
        self.status_label.setText("Отключено")
        self.status_label.setStyleSheet("color: gray;")
        self.tree.clear()
        self.info_text.clear()
        
    def on_progress(self, message):
        """Обновление статуса прогресса"""
        self.status_label.setText(message)
        
    def on_connection_success(self, disk_info, ssh_client):
        """Обработка успешного подключения"""
        self.progress_bar.setVisible(False)
        self.connect_button.setEnabled(True)
        self.disconnect_button.setEnabled(True)
        self.refresh_button.setEnabled(True)
        self.status_label.setText("Подключено успешно")
        self.status_label.setStyleSheet("color: green;")
        
        # Сохраняем SSH клиент для последующих запросов
        self.ssh_client = ssh_client
        
        # Парсим и отображаем данные
        self.parse_and_display_disk_info(disk_info)
        
    def on_connection_error(self, error_message):
        """Обработка ошибки подключения"""
        self.progress_bar.setVisible(False)
        self.connect_button.setEnabled(True)
        self.status_label.setText("Ошибка подключения")
        self.status_label.setStyleSheet("color: red;")
        QMessageBox.critical(self, "Ошибка подключения", error_message)
        
    def parse_and_display_disk_info(self, disk_info):
        """Парсинг и отображение информации о дисках в древовидной структуре"""
        # Парсим df -h для получения информации об использовании места
        df_data = {}
        df_lines = disk_info['df'].strip().split('\n')
        for line in df_lines[1:]:
            if line.strip():
                parts = line.split()
                if len(parts) >= 6:
                    device = parts[0]
                    size = parts[1]
                    used = parts[2]
                    available = parts[3]
                    use_percent = parts[4]
                    mount_point = ' '.join(parts[5:]) if len(parts) > 5 else ''
                    df_data[device] = {
                        'size': size,
                        'used': used,
                        'available': available,
                        'use_percent': use_percent,
                        'mount_point': mount_point
                    }
        
        # Парсим JSON из lsblk
        try:
            lsblk_data = json.loads(disk_info.get('lsblk_json', '{}'))
            blockdevices = lsblk_data.get('blockdevices', [])
        except:
            # Если JSON не доступен, используем текстовый вывод
            blockdevices = []
            self.info_text.setText(f"Ошибка парсинга JSON. Используйте текстовый вывод.\n\n{disk_info.get('lsblk', '')}")
        
        # Очищаем дерево
        self.tree.clear()
        
        # Счетчик дисков
        disk_num = 0
        
        # Создаем древовидную структуру
        for device in blockdevices:
            if device.get('type') == 'disk':
                disk_num += 1
                name = device.get('name', '')
                size = device.get('size', '0')
                model = device.get('model', '')
                serial = device.get('serial', '')
                
                # Форматируем размер
                size_formatted = self.format_size(size)
                
                # Создаем элемент диска
                disk_label = f"Диск {disk_num} ({name})"
                if model:
                    disk_label += f" - {model}"
                if serial:
                    disk_label += f" [{serial}]"
                
                disk_item = QTreeWidgetItem(self.tree)
                disk_item.setText(0, disk_label)
                disk_item.setText(1, size_formatted)
                disk_item.setText(2, "-")
                disk_item.setText(3, "-")
                disk_item.setText(4, "-")
                disk_item.setText(5, "-")
                disk_item.setText(6, "Диск")
                
                # Сохраняем данные в item
                disk_item.setData(0, Qt.UserRole, {'type': 'disk', 'name': name})
                
                # Стиль для диска
                font = QFont()
                font.setBold(True)
                disk_item.setFont(0, font)
                disk_item.setBackground(0, QColor(230, 240, 255))
                
                # Добавляем разделы
                children = device.get('children', [])
                for partition in children:
                    part_name = partition.get('name', '')
                    part_size = partition.get('size', '0')
                    part_type = partition.get('type', '')
                    part_fstype = partition.get('fstype', '')
                    part_mountpoint = partition.get('mountpoint', '')
                    
                    # Форматируем размер раздела
                    part_size_formatted = self.format_size(part_size)
                    
                    # Ищем информацию об использовании в df_data
                    device_path = f"/dev/{part_name}"
                    used_info = "-"
                    available_info = "-"
                    use_percent_info = "-"
                    
                    if device_path in df_data:
                        df_info = df_data[device_path]
                        used_info = df_info['used']
                        available_info = df_info['available']
                        use_percent_info = df_info['use_percent']
                        if part_mountpoint == '':
                            part_mountpoint = df_info['mount_point']
                    
                    # Создаем элемент раздела
                    part_label = f"Раздел {part_name}"
                    if part_fstype:
                        part_label += f" ({part_fstype})"
                    
                    part_item = QTreeWidgetItem(disk_item)
                    part_item.setText(0, part_label)
                    part_item.setText(1, part_size_formatted)
                    part_item.setText(2, used_info)
                    part_item.setText(3, available_info)
                    part_item.setText(4, use_percent_info)
                    part_item.setText(5, part_mountpoint if part_mountpoint else "-")
                    
                    # Определяем тип раздела для колонки "Инфо"
                    info_type = "Раздел"
                    if part_mountpoint == '/':
                        info_type = "Системный раздел"
                    elif part_mountpoint in ['/boot', '/boot/efi', '/var', '/usr', '/home']:
                        info_type = "Системный раздел"
                    elif part_fstype in ['swap']:
                        info_type = "Раздел подкачки"
                    
                    part_item.setText(6, info_type)
                    
                    # Сохраняем данные в item
                    part_item.setData(0, Qt.UserRole, {
                        'type': 'partition',
                        'name': part_name,
                        'mountpoint': part_mountpoint,
                        'path': part_mountpoint if part_mountpoint else None
                    })
                    
                    # Добавляем заглушку для возможности раскрытия
                    if part_mountpoint:
                        placeholder = QTreeWidgetItem(part_item)
                        placeholder.setText(0, "Загрузка...")
                        placeholder.setText(6, "Загрузка")
                        part_item.setChildIndicatorPolicy(QTreeWidgetItem.ShowIndicator)
                    
                    # Цветовая индикация использования
                    try:
                        use_value = int(use_percent_info.rstrip('%'))
                        if use_value >= 90:
                            for col in range(7):
                                part_item.setBackground(col, QColor(255, 200, 200))
                        elif use_value >= 75:
                            for col in range(7):
                                part_item.setBackground(col, QColor(255, 255, 200))
                    except:
                        pass
                
                # Разворачиваем диск для показа разделов
                disk_item.setExpanded(True)
        
        # Автоматически подгоняем ширину колонок
        self.tree.resizeColumnToContents(0)
        self.tree.resizeColumnToContents(1)
        
        # Отображаем детальную информацию
        detail_info = f"""
=== ИНФОРМАЦИЯ О ФАЙЛОВЫХ СИСТЕМАХ (df -h) ===
{disk_info['df']}

=== БЛОЧНЫЕ УСТРОЙСТВА (lsblk) ===
{disk_info['lsblk']}

=== ФИЗИЧЕСКИЕ ДИСКИ ===
{disk_info['devices']}
"""
        self.info_text.setText(detail_info)
    
    def on_item_expanded(self, item):
        """Обработка раскрытия элемента дерева"""
        data = item.data(0, Qt.UserRole)
        if not data:
            return
        
        # Если это раздел с точкой монтирования, загружаем файлы
        if data.get('type') == 'partition' and data.get('path'):
            # Удаляем заглушку если есть
            if item.childCount() > 0 and item.child(0).text(0) == "Загрузка...":
                item.removeChild(item.child(0))
            
            # Загружаем файлы
            self.load_directory(item, data['path'])
        
        # Если это папка, загружаем её содержимое
        elif data.get('type') == 'folder':
            path = data.get('path')
            if path:
                self.load_directory(item, path)
    
    def on_item_collapsed(self, item):
        """Обработка сворачивания элемента дерева"""
        pass
    
    def load_directory(self, parent_item, path):
        """Загрузка содержимого директории через SSH"""
        if not self.ssh_client:
            return
        
        # Проверяем, не загружены ли уже файлы
        if parent_item.childCount() > 0:
            first_child = parent_item.child(0)
            child_data = first_child.data(0, Qt.UserRole)
            if child_data and child_data.get('type') in ['file', 'folder']:
                return  # Уже загружено
        
        # Удаляем заглушку "Загрузка..." если есть
        if parent_item.childCount() > 0:
            placeholder = parent_item.child(0)
            if placeholder.text(0) == "Загрузка...":
                parent_item.removeChild(placeholder)
        
        # Добавляем заглушку "Загрузка..."
        placeholder = QTreeWidgetItem(parent_item)
        placeholder.setText(0, "Загрузка...")
        placeholder.setText(6, "Загрузка")
        parent_item.insertChild(0, placeholder)
        
        # Запускаем поток для загрузки файлов
        self.file_thread = SSHListFilesThread(self.ssh_client, path)
        self.file_thread.finished.connect(lambda files: self.on_files_loaded(parent_item, files, path))
        self.file_thread.error.connect(lambda msg: self.on_files_error(parent_item, msg))
        self.file_thread.start()
    
    def on_files_loaded(self, parent_item, files, path):
        """Обработка загруженных файлов"""
        # Удаляем заглушку "Загрузка..."
        if parent_item.childCount() > 0:
            placeholder = parent_item.child(0)
            if placeholder.text(0) == "Загрузка...":
                parent_item.removeChild(placeholder)
        
        # Если файлов нет, добавляем сообщение
        if not files:
            empty_item = QTreeWidgetItem(parent_item)
            empty_item.setText(0, "(пусто)")
            empty_item.setText(6, "Пусто")
            return
        
        for file_info in files:
            item = QTreeWidgetItem(parent_item)
            name = file_info['name']
            is_dir = file_info['is_dir']
            file_path = file_info['path']
            size = file_info['size']
            
            item.setText(0, name)
            item.setText(1, self.format_size_bytes(int(size)) if size.isdigit() else size)
            item.setText(2, "-")
            item.setText(3, "-")
            item.setText(4, "-")
            item.setText(5, "-")
            item.setText(6, "Папка" if is_dir else "Файл")
            
            # Сохраняем данные
            item.setData(0, Qt.UserRole, {
                'type': 'folder' if is_dir else 'file',
                'name': name,
                'path': file_path
            })
            
            # Если это папка, добавляем заглушку для возможности раскрытия
            if is_dir:
                placeholder = QTreeWidgetItem(item)
                placeholder.setText(0, "Загрузка...")
                placeholder.setText(6, "Загрузка")
                item.setChildIndicatorPolicy(QTreeWidgetItem.ShowIndicator)
    
    def on_files_error(self, parent_item, error_message):
        """Обработка ошибки загрузки файлов"""
        # Удаляем заглушку "Загрузка..."
        if parent_item.childCount() > 0:
            placeholder = parent_item.child(0)
            if placeholder.text(0) == "Загрузка...":
                parent_item.removeChild(placeholder)
        
        # Добавляем элемент с ошибкой красным цветом
        error_item = QTreeWidgetItem(parent_item)
        error_item.setText(0, "Ошибка")
        error_item.setText(6, "Ошибка")
        error_item.setToolTip(0, error_message)
        
        # Устанавливаем красный цвет для всех колонок
        for col in range(7):
            error_item.setForeground(col, QColor(255, 0, 0))
        
        # Сохраняем данные об ошибке
        error_item.setData(0, Qt.UserRole, {
            'type': 'error',
            'message': error_message
        })
    
    def format_size(self, size_bytes):
        """Форматирование размера из байт в читаемый формат"""
        try:
            size = int(size_bytes)
            for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
                if size < 1024.0:
                    return f"{size:.2f} {unit}"
                size /= 1024.0
            return f"{size:.2f} PB"
        except:
            return str(size_bytes)
    
    def format_size_bytes(self, size_bytes):
        """Форматирование размера из байт в читаемый формат (для файлов)"""
        try:
            size = int(size_bytes)
            for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
                if size < 1024.0:
                    if unit == 'B':
                        return f"{size} {unit}"
                    return f"{size:.2f} {unit}"
                size /= 1024.0
            return f"{size:.2f} PB"
        except:
            return str(size_bytes)
    
    def toggle_info_panel(self):
        """Переключение видимости панели детальной информации"""
        if self.info_panel_visible:
            self.info_panel.hide()
            self.toggle_info_button.setText("▲ Показать")
            self.info_panel_visible = False
        else:
            self.info_panel.show()
            self.toggle_info_button.setText("▼ Скрыть")
            self.info_panel_visible = True
    
    def show_context_menu(self, position):
        """Показ контекстного меню при правом клике"""
        item = self.tree.itemAt(position)
        if not item:
            return
        
        # Получаем данные элемента
        data = item.data(0, Qt.UserRole)
        if not data:
            return
        
        # Получаем путь в зависимости от типа элемента
        path = None
        item_type = data.get('type')
        
        if item_type == 'partition':
            path = data.get('path') or data.get('mountpoint')
        elif item_type in ['file', 'folder']:
            path = data.get('path')
        elif item_type == 'disk':
            # Для диска путь не имеет смысла
            return
        
        if not path:
            return
        
        # Создаем контекстное меню
        menu = QMenu(self)
        
        action_unix = menu.addAction("Копировать полный путь Unix")
        action_unix.triggered.connect(lambda: self.copy_path(path, 'unix'))
        
        action_windows = menu.addAction("Копировать полный путь Windows")
        action_windows.triggered.connect(lambda: self.copy_path(path, 'windows'))
        
        action_quotes = menu.addAction('Копировать в ""')
        action_quotes.triggered.connect(lambda: self.copy_path(path, 'quotes'))
        
        # Показываем меню
        menu.exec_(self.tree.viewport().mapToGlobal(position))
    
    def copy_path(self, path, format_type):
        """Копирование пути в буфер обмена в указанном формате"""
        clipboard = QApplication.clipboard()
        
        if format_type == 'unix':
            # Unix путь (как есть)
            clipboard.setText(path)
        elif format_type == 'windows':
            # Windows путь (заменяем / на \)
            windows_path = path.replace('/', '\\')
            clipboard.setText(windows_path)
        elif format_type == 'quotes':
            # Путь в кавычках
            quoted_path = f'"{path}"'
            clipboard.setText(quoted_path)
        
        self.status_label.setText(f"Путь скопирован: {path}")
        self.status_label.setStyleSheet("color: green;")
    
    def refresh_data(self):
        """Обновление данных о дисках"""
        if not self.ssh_client:
            QMessageBox.warning(self, "Ошибка", "Нет активного подключения")
            return
        
        # Блокируем кнопки во время обновления
        self.refresh_button.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 0)
        self.status_label.setText("Обновление данных...")
        self.status_label.setStyleSheet("color: blue;")
        
        # Запускаем поток для получения обновленных данных
        host = self.host_input.text().strip()
        port = self.port_input.text().strip() or "22"
        username = self.username_input.text().strip()
        password = self.password_input.text() if self.password_input.text() else None
        key_file = self.key_input.text().strip() if self.key_input.text().strip() else None
        
        try:
            port = int(port)
        except ValueError:
            port = 22
        
        # Закрываем старое подключение
        if self.ssh_client:
            try:
                self.ssh_client.close()
            except:
                pass
        
        # Запускаем новое подключение
        self.ssh_thread = SSHConnectionThread(host, port, username, password, key_file)
        self.ssh_thread.finished.connect(self.on_connection_success)
        self.ssh_thread.error.connect(self.on_refresh_error)
        self.ssh_thread.progress.connect(self.on_progress)
        self.ssh_thread.start()
    
    def on_refresh_error(self, error_message):
        """Обработка ошибки при обновлении"""
        self.progress_bar.setVisible(False)
        self.refresh_button.setEnabled(True)
        self.status_label.setText("Ошибка обновления")
        self.status_label.setStyleSheet("color: red;")
        QMessageBox.warning(self, "Ошибка обновления", f"Не удалось обновить данные:\n{error_message}")


def main():
    try:
        app = QApplication(sys.argv)
        app.setStyle('Fusion')  # Современный стиль
        
        window = MainWindow()
        window.show()
        
        sys.exit(app.exec_())
    except Exception as e:
        # Создаем файл с ошибкой для отладки
        error_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'error.log')
        try:
            with open(error_file, 'w', encoding='utf-8') as f:
                import traceback
                f.write(f"Ошибка при запуске программы:\n")
                f.write(f"{str(e)}\n\n")
                f.write("Полный traceback:\n")
                f.write(traceback.format_exc())
        except:
            pass
        
        # Показываем окно с ошибкой
        try:
            error_app = QApplication(sys.argv)
            msg = QMessageBox()
            msg.setIcon(QMessageBox.Critical)
            msg.setWindowTitle("Ошибка запуска LinDirStat")
            msg.setText(f"Произошла ошибка при запуске программы:\n\n{str(e)}\n\nПодробности сохранены в error.log")
            msg.exec_()
        except:
            pass
        
        sys.exit(1)


if __name__ == '__main__':
    main()

