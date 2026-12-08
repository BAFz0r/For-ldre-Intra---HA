# -*- coding: utf-8 -*-
"""Read ForældreIntra messages without modifying their read status."""

import collections
import json
import re
from urllib.parse import urlencode

from . import config, sbs4, schildren, semail, surllib

SECTION = "msg"


def msgFromJson(cname, jsn, threadId=""):
    if not isinstance(jsn, dict):
        config.clog(cname, "Beskeddata er ikke et JSON-objekt", -1)
        return None

    html = str(jsn.get("BaseText") or "") + str(jsn.get("PreviousMessagesText") or "")
    msg = semail.Message(cname, SECTION, html)
    msg.setTitle(str(jsn.get("Subject") or "Besked uden emne"))

    date_text = jsn.get("SentReceivedDateText")
    if date_text:
        try:
            msg.setDateTime(str(date_text))
        except (ValueError, TypeError, AssertionError):
            msg.mp["date_string"] = str(date_text)

    sender = jsn.get("SenderName")
    if sender:
        msg.setSender(str(sender))

    recipients = jsn.get("Recipients") or []
    groups = recipients.values() if isinstance(recipients, dict) else [recipients]
    names = []
    for group in groups:
        if not isinstance(group, list):
            continue
        for recipient in group:
            name = recipient.get("Name") if isinstance(recipient, dict) else recipient
            if name:
                names.append(str(name))
    if names:
        msg.setRecipient(", ".join(names))

    message_id = jsn.get("Id")
    if message_id is not None:
        message_id = str(message_id)
        msg.setMessageID((str(threadId), message_id) if threadId else message_id)

    msg.mp["source_data"] = {
        "message_id": message_id,
        "thread_id": str(threadId),
        "additional_link": jsn.get("AdditionalLinkUrl"),
        "attachments": jsn.get("AttachmentsLinks") or [],
        "read_status": jsn.get("IsRead"),
    }
    return msg


def parseTrayMessage(cname, bs, mid, sender):
    subject = bs.select_one("div.sk-message-subject-text")
    date = bs.select_one("div.sk-message-send-date")
    body = bs.select_one("div.sk-message-text")
    previous = bs.select("div.sk-message-text + a + div")
    attachments = [
        {"HrefAttributeValue": a.get("href"), "Text": a.get_text(strip=True)}
        for a in bs.select("div.sk-attachments-list a[href]")
    ]
    recipient_element = bs.select_one(
        ".sk-message-title-rows-container div.sk-message-senderrecipient-name"
    ) or bs.select_one("div.sk-message-senderrecipient-name")
    recipients = []
    if recipient_element:
        from bs4 import BeautifulSoup
        recipient_copy = BeautifulSoup(str(recipient_element), "html.parser")
        for element in recipient_copy.select("span, a.sk-message-show-more-link"):
            element.extract()
        recipients = [
            value.strip()
            for value in re.split(r"\s*(?:,| og )\s*", recipient_copy.get_text(" ", strip=True))
            if value.strip()
        ]

    return msgFromJson(cname, {
        "Id": int(mid),
        "SenderName": sender,
        "Subject": subject.get_text(strip=True) if subject else "Besked uden emne",
        "SentReceivedDateText": date.get_text(strip=True) if date else "",
        "BaseText": sbs4.contents2html(body) if body else "",
        "PreviousMessagesText": sbs4.contents2html(previous[0]) if previous else "",
        "AttachmentsLinks": attachments,
        "Recipients": recipients,
    })


def parseTrayMessages(cname, bs):
    messages = []
    for div in bs.select(".sk-message-list-item"):
        link = div.find("a", href=True)
        if link is None:
            continue
        url = link["href"]
        ids = re.findall(r"(?<=/message/)[0-9]+", url)
        if not ids:
            config.clog(cname, "Beskedlink uden ID", -1)
            continue
        mid = ids[0]
        if semail.hasSentMessage(tp=SECTION, mid=mid):
            continue
        sender_element = div.find("li", class_="sk-message-senderrecipient-name")
        sender = sender_element.get_text(strip=True) if sender_element else "Ukendt afsender"
        sender_match = re.match(r"^([^(]*)\s*\(.*\)$", sender)
        if sender_match:
            sender = sender_match.group(1).strip()
        try:
            detail = surllib.skoleGetURL(url, asSoup=True)
            message = parseTrayMessage(cname, detail, mid, sender)
            if message is not None:
                messages.append(message)
        except Exception as error:
            config.clog(cname, "Kunne ikke hente besked %s: %s" % (mid, error), -1)
    return messages


def parseMessages(cname, bs):
    main = bs.find("div", class_="sk-l-content-wrapper")
    if main is None:
        config.clog(cname, "Beskedcontainer mangler", -1)
        return []

    conversations = None
    for div in main.find_all("div"):
        for key, value in div.attrs.items():
            if "message" not in key.lower():
                continue
            if isinstance(value, list):
                value = " ".join(str(part) for part in value)
            if not isinstance(value, str) or len(value) < 100:
                continue
            try:
                payload = json.loads(value)
            except (ValueError, TypeError):
                continue
            if isinstance(payload, dict) and "Conversations" in payload:
                conversations = payload["Conversations"]
                break
        if conversations is not None:
            break

    if not isinstance(conversations, list):
        config.clog(cname, "Samtaledata mangler eller har ukendt format", -1)
        return []

    messages = []
    for conversation in conversations:
        if not isinstance(conversation, dict):
            continue
        thread_id = str(conversation.get("ThreadId") or "")
        latest_id = conversation.get("LatestMessageId")
        if latest_id is None:
            continue
        latest_id = str(latest_id)

        if thread_id:
            path = "/messages/conversations/loadmessagesforselectedconversation?" + urlencode({
                "threadId": thread_id,
                "takeFromRootMessageId": latest_id,
                "takeToMessageId": "0",
                "searchRequest": "",
            })
        else:
            path = "/messages/conversations/getmessageforthreadlessconversation?" + urlencode({
                "messageId": latest_id,
            })
        url = schildren.getChildURL(cname, path)
        try:
            response = surllib.skoleGetURL(url, asSoup=False, noCache=True, addTimeSuffix=True)
            payload = json.loads(response)
        except Exception as error:
            config.clog(cname, "Kunne ikke hente/fortolke samtale %s: %s" % (thread_id, error), -1)
            continue

        entries = payload if thread_id else [payload]
        if not isinstance(entries, list):
            config.clog(cname, "Samtale returnerede ikke en liste", -1)
            continue
        for item in reversed(entries):
            if not isinstance(item, dict) or item.get("Id") is None:
                continue
            mid = str(item["Id"])
            if semail.hasSentMessage(tp=SECTION, mid=(thread_id, mid)):
                continue
            try:
                message = msgFromJson(cname, item, thread_id)
                if message is not None:
                    messages.append(message)
            except Exception as error:
                config.clog(cname, "Kunne ikke fortolke besked %s: %s" % (mid, error), -1)
    return messages


def getMsgsForChild(cname):
    dtype = surllib.getBrowser().getState("dialogue")
    if dtype == "conversations":
        url = schildren.getChildURL(cname, "/messages/conversations")
        return parseMessages(cname, surllib.skoleGetURL(url, asSoup=True, noCache=True))
    if dtype == "inbox":
        messages = []
        for tray in ("inbox", "outbox"):
            url = schildren.getChildURL(cname, "/messages/" + tray)
            messages.extend(parseTrayMessages(cname, surllib.skoleGetURL(url, asSoup=True, noCache=True)))
        return messages
    config.clog(cname, "Ukendt beskedvisning: %r" % dtype, -1)
    return []


@config.Section(SECTION)
def skoleDialogue(cnames):
    """Beskeder."""
    messages = collections.OrderedDict()
    for cname in cnames:
        for message in getMsgsForChild(cname):
            if message is None or message.hasBeenSent():
                continue
            mid = message.getLongMessageID()
            if mid in messages:
                messages[mid].addChild(cname)
            else:
                messages[mid] = message

    for message in messages.values():
        config.clog(", ".join(message.getChildren()), "Gemmer besked: %s" % message.mp.get("title", "Uden titel"), 2)
        message.maybeSend()
