"""Python 3 adapter around the original fskintra parsers."""
from __future__ import annotations

from argparse import Namespace
from copy import deepcopy
from pathlib import Path
import logging
import tempfile
from typing import Any

_LOGGER = logging.getLogger(__name__)


from .errors import FskintraAuthenticationError, FskintraError


class FskintraClient:
    def __init__(self, hostname: str, username: str, password: str, login_type: str) -> None:
        self.hostname = hostname.removeprefix("https://").removeprefix("http://").rstrip("/")
        self.username = username
        self.password = password
        self.login_type = login_type
        self._known_messages: list[dict[str, Any]] = []
        self._cache_dir = tempfile.mkdtemp(prefix="fskintra-")

    def _configure_legacy(self) -> None:
        from .legacy import config, schildren, surllib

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
            sections={"frp", "ctc", "msg", "doc", "hwk", "pht", "sgn", "pln"},
            email="",
            senderemail="",
            smtphostname="",
            smtpport=25,
            smtpusername="",
            smtppassword="",
        )
        # Preserve browser cookies and the child map between coordinator polls.
        # They are reset only when a new client instance is created.

    def _patch_message_sink(self, collected: list[dict[str, Any]]) -> None:
        from .legacy import semail

        known_ids = {item.get("id") for item in self._known_messages}
        known_hashes = {(item.get("type"), item.get("md5")) for item in self._known_messages}

        def has_sent_message(date: str = "", tp: str = "", md5: str = "", mid: Any = "") -> list[str]:
            if not any((date, md5, mid)):
                return []
            if isinstance(mid, (list, tuple)):
                mid = "--".join(str(value) for value in mid)
            matches = []
            for item in self._known_messages:
                if tp and item.get("type") != tp:
                    continue
                if md5 and item.get("md5") != md5:
                    continue
                if mid and str(item.get("source_id", "")) != str(mid):
                    continue
                if date and item.get("date") != date:
                    continue
                matches.append(str(item.get("id", "stored")))
            return matches

        def maybe_store(message: Any) -> bool:
            message.prepareMessage()
            message_id = message.getMessageID()
            if message_id in known_ids or (message.mp.get("type"), message.mp.get("md5")) in known_hashes:
                return False
            data = deepcopy(message.mp)
            data["id"] = message_id
            data["source_id"] = data.get("mid", "")
            data["attachments"] = data.pop("attatchments", [])
            data.pop("date_ts", None)
            collected.append(data)
            known_ids.add(message_id)
            known_hashes.add((data.get("type"), data.get("md5")))
            return True

        semail.hasSentMessage = has_sent_message
        def has_been_sent(message: Any) -> bool:
            # The legacy code sometimes checks before prepareMessage(), so ensure
            # the content hash exists before consulting persistent storage.
            message.prepareMessage()
            return bool(has_sent_message(
                tp=message.mp.get("type", ""),
                md5=message.mp.get("md5", ""),
                mid=message.mp.get("mid", "") or "",
            ))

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
        except Exception as error:
            raise FskintraError(str(error)) from error

    def fetch(self, known_messages: list[dict[str, Any]]) -> dict[str, Any]:
        self._known_messages = known_messages
        self._configure_legacy()
        collected: list[dict[str, Any]] = []
        self._patch_message_sink(collected)

        try:
            from .legacy import (
                pgConfirm, pgContacts, pgDialogue, pgDocuments, pgFrontpage,
                pgHomework, pgPhotos, pgSignup, pgWeekplans, schildren,
            )
            children = schildren.getChildren()
        except SystemExit as error:
            raise FskintraAuthenticationError("ForældreIntra-login mislykkedes") from error
        except Exception as error:
            raise FskintraError(str(error)) from error

        sections = [
            ("frp", pgFrontpage.skoleFrontpage, True),
            ("ctc", pgContacts.skoleContacts, False),
            ("msg", pgDialogue.skoleDialogue, True),
            ("doc", pgDocuments.skoleDocuments, False),
            ("hwk", pgHomework.skoleHomework, False),
            ("pht", pgPhotos.skolePhotos, False),
            ("sgn", pgSignup.skoleSignup, False),
            ("pln", pgWeekplans.skoleWeekplans, False),
        ]
        errors: dict[str, str] = {}
        for section, function, all_children_at_once in sections:
            try:
                if all_children_at_once:
                    function(children)
                else:
                    for child in children:
                        function(child)
            except Exception as error:
                _LOGGER.exception("Kunne ikke hente sektion %s", section)
                errors[section] = str(error)

        return {"children": children, "new_messages": collected, "errors": errors}
