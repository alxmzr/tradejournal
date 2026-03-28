"""
Trading OS — Google Drive Backup (Этап 5)
=========================================
Автоматически синхронизирует trading_journal.db с Google Drive.

Настройка (одноразово):
  1. Зайди в https://console.cloud.google.com
  2. Создай проект → включи Google Drive API
  3. Создай OAuth 2.0 credentials (Desktop App) → скачай credentials.json
  4. Положи credentials.json рядом с этим файлом
  5. При первом запуске откроется браузер для авторизации → создастся token.json

После этого бэкапы работают полностью автоматически.

Режим Service Account (для серверов без браузера):
  - Создай Service Account → скачай service_account.json
  - Укажи GDRIVE_SERVICE_ACCOUNT_FILE=service_account.json в .env
"""

import os
import json
import shutil
import logging
import hashlib
import threading
from datetime import datetime
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)


class GoogleDriveBackup:
    """
    Управляет бэкапами SQLite БД в Google Drive.

    Возможности:
    - Загрузка / обновление файла БД в указанную папку Drive
    - Версионирование: хранит до N последних бэкапов
    - Дедупликация: не загружает файл если он не изменился (по MD5)
    - Async-режим: бэкап в фоновом потоке, не блокирует UI
    - Статус последнего бэкапа с временной меткой
    """

    def __init__(
        self,
        db_path: str = "trading_journal.db",
        folder_name: str = "TradingOS_Backups",
        credentials_file: str = "credentials.json",
        token_file: str = "token.json",
        service_account_file: Optional[str] = None,
        max_versions: int = 10,
    ):
        self.db_path           = Path(db_path)
        self.folder_name       = folder_name
        self.credentials_file  = credentials_file
        self.token_file        = token_file
        self.service_account_file = service_account_file or os.getenv("GDRIVE_SERVICE_ACCOUNT_FILE")
        self.max_versions      = max_versions

        self._service          = None   # Google API service, lazy-init
        self._folder_id        = None   # Drive folder id, cached
        self._last_md5         = None   # hash of last uploaded file
        self._last_backup_time = None
        self._last_backup_status = "never"
        self._lock             = threading.Lock()

    # ── Public API ────────────────────────────────────────────────────────────

    @property
    def is_configured(self) -> bool:
        """Проверяет, можно ли подключиться к Drive."""
        if self.service_account_file and Path(self.service_account_file).exists():
            return True
        return Path(self.credentials_file).exists()

    @property
    def status(self) -> dict:
        return {
            "configured":    self.is_configured,
            "last_backup":   self._last_backup_time.isoformat() if self._last_backup_time else None,
            "last_status":   self._last_backup_status,
            "folder_name":   self.folder_name,
            "db_path":       str(self.db_path),
        }

    def backup_now(self, async_mode: bool = True) -> bool:
        """
        Запустить бэкап немедленно.
        async_mode=True — в фоновом потоке (не блокирует UI).
        Возвращает True если бэкап запущен/выполнен успешно.
        """
        if not self.is_configured:
            logger.warning("Google Drive не настроен — пропускаю бэкап")
            return False

        if async_mode:
            t = threading.Thread(target=self._do_backup, daemon=True)
            t.start()
            return True
        else:
            return self._do_backup()

    def backup_after_change(self):
        """
        Вызывается автоматически после каждого изменения в БД.
        Всегда асинхронный — не задерживает запись сделки.
        """
        self.backup_now(async_mode=True)

    def restore_latest(self, restore_path: Optional[str] = None) -> bool:
        """
        Скачать последнюю версию БД из Drive.
        restore_path — куда сохранить (по умолчанию — рядом с текущей БД с суффиксом .restored)
        """
        try:
            service = self._get_service()
            folder_id = self._get_or_create_folder(service)

            files = self._list_backups(service, folder_id)
            if not files:
                logger.warning("Нет бэкапов в Drive для восстановления")
                return False

            latest = files[0]  # отсортировано по дате: новые первые
            target = restore_path or str(self.db_path.with_suffix(".restored.db"))

            request = service.files().get_media(fileId=latest["id"])
            with open(target, "wb") as f:
                import io
                from googleapiclient.http import MediaIoBaseDownload
                downloader = MediaIoBaseDownload(f, request)
                done = False
                while not done:
                    _, done = downloader.next_chunk()

            logger.info(f"БД восстановлена из Drive → {target}")
            return True

        except Exception as e:
            logger.error(f"Ошибка восстановления: {e}")
            return False

    def list_backups(self) -> list:
        """Вернуть список версий бэкапов из Drive."""
        try:
            service = self._get_service()
            folder_id = self._get_or_create_folder(service)
            return self._list_backups(service, folder_id)
        except Exception as e:
            logger.error(f"Ошибка получения списка бэкапов: {e}")
            return []

    # ── Internal backup logic ─────────────────────────────────────────────────

    def _do_backup(self) -> bool:
        with self._lock:
            try:
                if not self.db_path.exists():
                    logger.warning(f"БД не найдена: {self.db_path}")
                    return False

                # Дедупликация: проверяем MD5
                current_md5 = self._file_md5(self.db_path)
                if current_md5 == self._last_md5:
                    logger.debug("БД не изменилась — пропускаю бэкап")
                    return True

                service   = self._get_service()
                folder_id = self._get_or_create_folder(service)

                # Имя файла с временной меткой
                ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
                backup_name = f"trading_journal_{ts}.db"

                # Загружаем копию БД (не сам файл — он может быть заблокирован SQLite)
                tmp_path = self.db_path.with_suffix(".backup_tmp.db")
                shutil.copy2(self.db_path, tmp_path)

                try:
                    self._upload_file(service, folder_id, tmp_path, backup_name)
                finally:
                    tmp_path.unlink(missing_ok=True)

                # Также обновляем "latest" файл (удобно для восстановления)
                self._update_latest(service, folder_id)

                # Чистим старые версии
                self._prune_old_versions(service, folder_id)

                self._last_md5         = current_md5
                self._last_backup_time = datetime.utcnow()
                self._last_backup_status = "success"
                logger.info(f"✅ Бэкап успешно загружен в Google Drive: {backup_name}")
                return True

            except Exception as e:
                self._last_backup_status = f"error: {e}"
                logger.error(f"❌ Ошибка бэкапа в Google Drive: {e}")
                return False

    def _upload_file(self, service, folder_id: str, file_path: Path, remote_name: str):
        from googleapiclient.http import MediaFileUpload

        media = MediaFileUpload(str(file_path), mimetype="application/x-sqlite3")
        file_metadata = {"name": remote_name, "parents": [folder_id]}

        service.files().create(
            body=file_metadata,
            media_body=media,
            fields="id,name",
        ).execute()

    def _update_latest(self, service, folder_id: str):
        """Обновляет файл trading_journal_LATEST.db в Drive."""
        from googleapiclient.http import MediaFileUpload

        tmp_path = self.db_path.with_suffix(".latest_tmp.db")
        shutil.copy2(self.db_path, tmp_path)
        try:
            # Найти существующий latest
            results = service.files().list(
                q=f"name='trading_journal_LATEST.db' and '{folder_id}' in parents and trashed=false",
                fields="files(id)",
            ).execute()
            existing = results.get("files", [])

            media = MediaFileUpload(str(tmp_path), mimetype="application/x-sqlite3")
            if existing:
                service.files().update(
                    fileId=existing[0]["id"],
                    media_body=media,
                ).execute()
            else:
                service.files().create(
                    body={"name": "trading_journal_LATEST.db", "parents": [folder_id]},
                    media_body=media,
                    fields="id",
                ).execute()
        finally:
            tmp_path.unlink(missing_ok=True)

    def _prune_old_versions(self, service, folder_id: str):
        """Удаляет бэкапы старше max_versions."""
        files = self._list_backups(service, folder_id)
        # Убираем LATEST из счёта
        versioned = [f for f in files if "LATEST" not in f["name"]]
        to_delete = versioned[self.max_versions:]
        for f in to_delete:
            try:
                service.files().delete(fileId=f["id"]).execute()
                logger.debug(f"Удалён старый бэкап: {f['name']}")
            except Exception:
                pass

    def _list_backups(self, service, folder_id: str) -> list:
        results = service.files().list(
            q=f"'{folder_id}' in parents and trashed=false",
            orderBy="createdTime desc",
            fields="files(id,name,createdTime,size)",
        ).execute()
        return results.get("files", [])

    # ── Google API auth ───────────────────────────────────────────────────────

    def _get_service(self):
        if self._service:
            return self._service

        try:
            from googleapiclient.discovery import build
        except ImportError:
            raise RuntimeError(
                "Установи: pip install google-api-python-client google-auth-httplib2 google-auth-oauthlib"
            )

        # Service Account (для серверов)
        if self.service_account_file and Path(self.service_account_file).exists():
            from google.oauth2 import service_account
            creds = service_account.Credentials.from_service_account_file(
                self.service_account_file,
                scopes=["https://www.googleapis.com/auth/drive.file"],
            )
            self._service = build("drive", "v3", credentials=creds)
            return self._service

        # OAuth2 (для локального использования)
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
        from google.auth.transport.requests import Request

        SCOPES = ["https://www.googleapis.com/auth/drive.file"]
        creds  = None

        if Path(self.token_file).exists():
            creds = Credentials.from_authorized_user_file(self.token_file, SCOPES)

        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            else:
                flow = InstalledAppFlow.from_client_secrets_file(
                    self.credentials_file, SCOPES
                )
                creds = flow.run_local_server(port=0)
            with open(self.token_file, "w") as token:
                token.write(creds.to_json())

        self._service = build("drive", "v3", credentials=creds)
        return self._service

    def _get_or_create_folder(self, service) -> str:
        if self._folder_id:
            return self._folder_id

        # Ищем папку
        results = service.files().list(
            q=f"name='{self.folder_name}' and mimeType='application/vnd.google-apps.folder' and trashed=false",
            fields="files(id,name)",
        ).execute()
        files = results.get("files", [])

        if files:
            self._folder_id = files[0]["id"]
        else:
            # Создаём папку
            folder = service.files().create(
                body={
                    "name": self.folder_name,
                    "mimeType": "application/vnd.google-apps.folder",
                },
                fields="id",
            ).execute()
            self._folder_id = folder["id"]
            logger.info(f"Создана папка в Google Drive: {self.folder_name}")

        return self._folder_id

    # ── Helpers ───────────────────────────────────────────────────────────────

    @staticmethod
    def _file_md5(path: Path) -> str:
        h = hashlib.md5()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
