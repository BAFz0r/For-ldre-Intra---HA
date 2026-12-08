"""Python 3 adapter for the original fskintra parsers."""
from __future__ import annotations

from argparse import Namespace
from copy import deepcopy
import logging
import tempfile
from typing import Any

from .errors import FskintraAuthenticationError, FskintraError
from .storage import extract_message_text

_LOGGER = logging.getLogger(__name__)


class FskintraClient:
    def __init__(self, hostname: str, username: str, password: str, login_type: str) -> None:
        self.hostname = hostname.removeprefix("https://").removeprefix("http://").rstrip("/")
        self.username = username
        self.password = password
        self.login_type = login_type
        self._known_messages: list[dict[str, Any]] = []
        self._cache_dir = tempfile.mkdtemp(prefix="fskintra-")

    def _configure_legacy(self) -> None:
        from .legacy import config
        config.options = Namespace(
            hostname=self.hostname,
            username=self.username,
            password=self.password,
            logintype=self.login_type,
            cachedir=self._cache_dir,
            msgdir=self._cache_dir,
            skipcache=False,
            catchup=True,
            fullupdate=True,
            verbosity=0,
            sections={"frp", "msg", "doc", "hwk", "pht", "pln"},
            email="",
            senderemail="",
            smtphostname="",
            smtpport=25,
            smtpusername="",
            smtppassword="",
        )

    def _patch_message_sink(self, collected: list[dict[str, Any]]) -> None:
        from .legacy import semail

        known_ids = {str(item["id"]) for item in self._known_messages if item.get("id") is not None}
        known_hashes = {
            (item.get("type"), item["md5"])
            for item in self._known_messages
            if item.get("md5")
        }

        def normalize_id(value: Any) -> str:
            if isinstance(value, (list, tuple)):
                return "--".join(str(part) for part in value)
            return "" if value is None else str(value)

        def has_sent_message(date: str = "", tp: str = "", md5: str = "", mid: Any = "") -> list[str]:
            if not any((date, md5, mid)):
                return []
            normalized_mid = normalize_id(mid)
            matches: list[str] = []
            for item in self._known_messages:
                if tp and item.get("type") != tp:
                    continue
                if md5 and item.get("md5") != md5:
                    continue
                if normalized_mid and normalize_id(item.get("source_id")) != normalized_mid:
                    continue
                if date and item.get("date") != date:
                    continue
                matches.append(str(item.get("id", "stored")))
            return matches

        def maybe_store(message: Any) -> bool:
            message.prepareMessage()
            message_id = normalize_id(message.getMessageID())
            message_type = message.mp.get("type")
            message_hash = message.mp.get("md5")
            if message_id in known_ids:
                return False
            if message_hash and (message_type, message_hash) in known_hashes:
                return False

            data = deepcopy(message.mp)
            data["id"] = message_id
            data["source_id"] = normalize_id(data.get("mid"))
            data["attachments"] = data.pop("attatchments", [])
            data.pop("date_ts", None)
            data["text"] = extract_message_text(data.get("html"))
            # Keep the original sender supplied by the legacy scraper.
            collected.append(data)
            known_ids.add(message_id)
            if message_hash:
                known_hashes.add((message_type, message_hash))
            return True

        def has_been_sent(message: Any) -> bool:
            message.prepareMessage()
            return bool(has_sent_message(
                tp=message.mp.get("type", ""),
                md5=message.mp.get("md5", ""),
                mid=message.mp.get("mid", "") or "",
            ))

        semail.hasSentMessage = has_sent_message
        semail.Message.hasBeenSent = has_been_sent
        semail.Message.maybeSend = maybe_store
        semail.Message.send = maybe_store
        semail.Message.store = maybe_store

    def test_connection(self) -> None:
        self._configure_legacy()
        try:
            from .legacy import surllib
            result = surllib.skoleLogin()
            if not result:
                raise FskintraAuthenticationError("Login returnerede ingen data")
        except SystemExit as error:
            raise FskintraAuthenticationError("Login blev afvist") from error
        except FskintraAuthenticationError:
            raise
        except Exception as error:
            raise FskintraError(str(error)) from error

    def fetch(self, known_messages: list[dict[str, Any]]) -> dict[str, Any]:
        self._known_messages = known_messages
        self._configure_legacy()
        collected: list[dict[str, Any]] = []
        self._patch_message_sink(collected)
        try:
            from .legacy import (
                pgDialogue, pgDocuments, pgFrontpage,
                pgHomework, pgPhotos, pgWeekplans, schildren,
            )
            children = schildren.getChildren()
        except SystemExit as error:
            raise FskintraAuthenticationError("ForældreIntra-login mislykkedes") from error
        except Exception as error:
            raise FskintraError(str(error)) from error

        sections = [
            ("frp", pgFrontpage.skoleFrontpage),
            ("msg", pgDialogue.skoleDialogue),
            ("doc", pgDocuments.skoleDocuments),
            ("hwk", pgHomework.skoleHomework),
            ("pht", pgPhotos.skolePhotos),
            ("pln", pgWeekplans.skoleWeekplans),
        ]
        errors: dict[str, str] = {}
        for section, function in sections:
            try:
                function.run(children)
            except Exception as error:
                _LOGGER.exception("Kunne ikke hente sektion %s", section)
                errors[section] = str(error)
        _LOGGER.debug(
            "ForældreIntra scraping afsluttet. Børn: %d, nye beskeder: %d, fejl: %d",
            len(children), len(collected), len(errors),
        )
        return {"children": children, "new_messages": collected, "errors": errors}
