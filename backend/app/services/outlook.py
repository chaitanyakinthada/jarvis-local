"""Read-only access to the default classic Outlook profile on Windows."""

import asyncio
import importlib.util
import logging
import os
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Callable, TypeVar

logger = logging.getLogger(__name__)

OUTLOOK_INBOX_FOLDER = 6
MAX_MESSAGE_BODY_CHARACTERS = 100_000
T = TypeVar("T")


class OutlookConfigurationError(RuntimeError):
    pass


class OutlookNotConnectedError(RuntimeError):
    pass


class OutlookMessageNotFoundError(RuntimeError):
    pass


class OutlookProfileError(RuntimeError):
    pass


class _VisibleTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.hidden_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "head"}:
            self.hidden_depth += 1
        elif tag in {"br", "p", "div", "li", "tr"} and not self.hidden_depth:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "head"} and self.hidden_depth:
            self.hidden_depth -= 1
        elif tag in {"p", "div", "li", "tr"} and not self.hidden_depth:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.hidden_depth:
            self.parts.append(data)


def _body_as_text(content: str) -> str:
    parser = _VisibleTextParser()
    parser.feed(content)
    return re.sub(r"\n[ \t]*\n+", "\n\n", "".join(parser.parts)).strip()


def is_classic_outlook_available() -> bool:
    if os.name != "nt" or importlib.util.find_spec("win32com") is None:
        return False
    import winreg

    for key_path in (
        r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\OUTLOOK.EXE",
        r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\App Paths\OUTLOOK.EXE",
    ):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key_path) as key:
                executable, _ = winreg.QueryValueEx(key, "")
            if Path(executable).is_file():
                return True
        except FileNotFoundError:
            continue
    return False


def _with_outlook_namespace(operation: Callable[[object], T]) -> T:
    if os.name != "nt":
        raise OutlookConfigurationError(
            "Classic Outlook integration is available only on Windows."
        )
    try:
        import pythoncom
        import pywintypes
        import win32com.client
    except ImportError as error:
        raise OutlookConfigurationError(
            "Install the backend dependencies, including pywin32, to use classic Outlook."
        ) from error

    pythoncom.CoInitialize()
    try:
        application = win32com.client.Dispatch("Outlook.Application")
        namespace = application.GetNamespace("MAPI")
        namespace.Logon("", "", False, False)
        return operation(namespace)
    except pywintypes.com_error as error:
        logger.warning("classic_outlook_com_failure hresult=%s", error.hresult)
        raise OutlookProfileError(
            "JARVIS could not access the classic Outlook profile. Open Outlook and confirm "
            "your profile is set up, then try again."
        ) from error
    finally:
        pythoncom.CoUninitialize()


def _as_iso_datetime(value: object) -> str:
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value or "")


def _message_summary(item: object) -> dict:
    body = str(getattr(item, "Body", "") or "")
    return {
        "id": str(getattr(item, "EntryID", "") or ""),
        "subject": str(getattr(item, "Subject", "") or "(No subject)"),
        "sender": str(getattr(item, "SenderName", "") or "Unknown sender"),
        "sender_address": str(getattr(item, "SenderEmailAddress", "") or ""),
        "received_at": _as_iso_datetime(getattr(item, "ReceivedTime", "")),
        "preview": body[:300].strip(),
        "is_read": not bool(getattr(item, "UnRead", False)),
    }


class OutlookService:
    def __init__(self) -> None:
        self._connected = False
        self._known_message_ids: set[str] = set()

    async def status(self) -> dict[str, str | bool | None]:
        available = is_classic_outlook_available()
        return {
            "configured": available,
            "connected": available and self._connected,
            "status": "connected" if self._connected else "disconnected",
            "account": None,
            "error": None,
        }

    async def connect(self) -> dict[str, str | bool | None]:
        if not is_classic_outlook_available():
            raise OutlookConfigurationError(
                "Classic Outlook for Windows was not detected. Install classic Outlook "
                "and the backend dependencies, then restart JARVIS."
            )
        await asyncio.to_thread(
            _with_outlook_namespace,
            lambda namespace: namespace.GetDefaultFolder(OUTLOOK_INBOX_FOLDER).EntryID,
        )
        self._connected = True
        return await self.status()

    async def disconnect(self) -> None:
        self._connected = False
        self._known_message_ids.clear()

    async def list_messages(self, search: str = "", top: int = 30) -> list[dict]:
        if not self._connected:
            raise OutlookNotConnectedError("Choose Use Outlook profile before reading mail.")
        top = min(max(top, 1), 50)

        def read_inbox(namespace):
            inbox = namespace.GetDefaultFolder(OUTLOOK_INBOX_FOLDER)
            items = inbox.Items
            items.Sort("[ReceivedTime]", True)
            result = []
            for index in range(1, min(items.Count, top) + 1):
                item = items.Item(index)
                if getattr(item, "Class", None) == 43:
                    result.append(_message_summary(item))
            return result

        messages = await asyncio.to_thread(_with_outlook_namespace, read_inbox)
        self._known_message_ids = {message["id"] for message in messages if message["id"]}
        query = search.casefold().strip()
        if not query:
            return messages
        return [
            message
            for message in messages
            if query
            in " ".join(
                [message["subject"], message["sender"], message["preview"]]
            ).casefold()
        ]

    async def get_message(self, message_id: str) -> dict:
        if not self._connected:
            raise OutlookNotConnectedError("Choose Use Outlook profile before reading mail.")
        if not message_id or len(message_id) > 1024 or message_id not in self._known_message_ids:
            raise OutlookMessageNotFoundError(
                "That message is not in the currently loaded inbox. Refresh the inbox and try again."
            )

        def read_message(namespace):
            inbox = namespace.GetDefaultFolder(OUTLOOK_INBOX_FOLDER)
            item = namespace.GetItemFromID(message_id, inbox.StoreID)
            parent = getattr(item, "Parent", None)
            if (
                getattr(item, "Class", None) != 43
                or getattr(parent, "EntryID", None) != inbox.EntryID
            ):
                raise OutlookNotConnectedError("The requested item is not an inbox message.")
            result = _message_summary(item)
            result["body"] = _body_as_text(
                str(getattr(item, "Body", "") or "")[:MAX_MESSAGE_BODY_CHARACTERS]
            )
            return result

        return await asyncio.to_thread(_with_outlook_namespace, read_message)


outlook_service = OutlookService()
