# -*- coding: utf-8 -*-

import collections
import json
import re

from . import config
from . import sbs4
from . import schildren
from . import semail
from . import surllib

SECTION = 'msg'


def msgFromJson(cname, jsn, threadId=''):
    """Convert a conversation JSON object without assuming optional fields."""
    if not isinstance(jsn, dict):
        config.clog(cname, 'Beskeddata var ikke et JSON-objekt', -1)
        return None
    html = (jsn.get('BaseText') or '') + (jsn.get('PreviousMessagesText') or '')
    msg = semail.Message(cname, SECTION, html)
    msg.setTitle(str(jsn.get('Subject') or 'Besked uden emne'))
    date_text = jsn.get('SentReceivedDateText')
    if date_text:
        try:
            msg.setDateTime(str(date_text))
        except (ValueError, AssertionError):
            msg.mp['date_string'] = str(date_text)
    sender = jsn.get('SenderName')
    if sender:
        msg.setSender(str(sender))
    recipients = jsn.get('Recipients') or []
    names = []
    groups = recipients.values() if isinstance(recipients, dict) else [recipients]
    for group in groups:
        if not isinstance(group, list):
            continue
        for recipient in group:
            name = recipient.get('Name') if isinstance(recipient, dict) else str(recipient)
            if name:
                names.append(name)
    if names:
        msg.setRecipient(', '.join(names))
    message_id = str(jsn.get('Id') or '')
    if message_id:
        msg.setMessageID((str(threadId), message_id) if threadId else message_id)
    return msg


def parseTrayMessage(cname, bs, mid, sender):
    '''Parse single message (old message view)'''
    jsn = {}
    jsn['Id'] = int(mid)
    jsn['SenderName'] = sender
    jsn['AdditionalLinkUrl'] = ''
    jsn['Subject'] = sbs4.find1orFail(bs, 'div.sk-message-subject-text', True)
    jsn['SentReceivedDateText'] = sbs4.find1orFail(
        bs, 'div.sk-message-send-date', True)
    jsn['BaseText'] = sbs4.contents2html(sbs4.find1orFail(
        bs, 'div.sk-message-text'))

    # Maybe we also have "Reply/Forward text"
    div = bs.select('div.sk-message-text + a + div')
    jsn['PreviousMessagesText'] = sbs4.contents2html(div[0]) if div else ''

    # Do we have any attachments?
    jsn['AttachmentsLinks'] = []
    for a in bs.select('div.sk-attachments-list a'):
        jsn['AttachmentsLinks'].append({
            'HrefAttributeValue': a['href'],
            'Text': a.text.strip()
        })

    # Find list of recipients
    s = 'div.sk-message-senderrecipient-name'
    if bs.select('.sk-message-title-rows-container ' + s):
        rec = sbs4.find1orFail(bs, '.sk-message-title-rows-container ' + s)
    else:
        rec = sbs4.find1orFail(bs, s)
    rec.span.extract()  # remove 'Til:'
    more = rec.find('a', 'sk-message-show-more-link')
    if more:
        more.extract()  # remove Vis ... mere
    jsn['Recipients'] = re.split(r'\s*(?:,| og )\s*', rec.text.strip())

    return msgFromJson(cname, jsn)


def parseTrayMessages(cname, bs):
    '''Look for new messages in a message tray (old message view)'''
    msgs = []

    for div in bs.select('.sk-message-list-item'):
        link = div.find('a', href=True)
        if link is None:
            continue
        url = link['href']

        mid = re.findall('(?<=/message/)[0-9]+', url)
        assert(len(mid) == 1 and mid[0])
        mid = mid[0]

        sender = div.find('li', 'sk-message-senderrecipient-name').text.strip()
        m = re.match(r'^([^(]*) \(.*\)$', sender)
        if m:
            sender = m.group(1)

        # We could also get the title
        title = div.find('div', 'sk-message-title').text.strip()

        if semail.hasSentMessage(tp=SECTION, mid=mid):
            continue

        config.clog(cname, 'Henter ny besked: %s - %s' % (sender, title), 2)
        bs = surllib.skoleGetURL(url, True)

        msg = parseTrayMessage(cname, bs, mid, sender)
        msgs.append(msg)

    return msgs


def markMessageAsRead(cname, mid, isRead=True):
    assert(type(mid) in [str, str])
    isRead = 'true' if isRead else 'false'
    url = schildren.getChildURL(cname, '/messages/UpdateMessagesReadState')
    data = {'selectionState[MessageIds][]': mid, 'isRead': isRead}
    config.clog(cname, 'Markerer besked #%s som læst' % mid, 3)
    surllib.skoleGetURL(url, noCache=True, postData=data)


def parseMessages(cname, bs):
    '''Look for new messages in each conversation'''
    # Look for a div with a very long attribute with json
    main = bs.find('div', 'sk-l-content-wrapper')
    conversations = None
    for d in main.findAll('div'):
        for a in d.attrs:
            if 'message' not in a.lower() or len(d[a]) < 100:
                continue
            try:
                jsn = json.loads(d[a])
                if type(jsn) == dict:
                    conversations = jsn.get('Conversations')
                    break
            except ValueError:
                continue

    if not conversations:
        config.clog(cname, 'Ingen beskeder fundet?!?', -1)
        return []

    emsgs = []
    for i, c in enumerate(conversations[::1]):
        tid = c.get('ThreadId')
        lmid = str(c.get('LatestMessageId'))
        if not tid:
            # ThreadId can be empty if this is a msg to all students
            tid = ''
        if not lmid:
            config.clog(cname, 'Noget galt i tråd #%d %r %r'
                        % (i, tid, lmid), -1)
            continue

        if semail.hasSentMessage(tp=SECTION, mid=(tid, lmid)):
            continue

        # This last messages has not been seen - load the entire conversation
        if tid:
            suffix = (
                '/messages/conversations/loadmessagesforselectedconversation' +
                '?threadId=' + tid +
                '&takeFromRootMessageId=' + lmid +
                '&takeToMessageId=0' +
                '&searchRequest=')
        else:
            suffix = (
                '/messages/conversations/getmessageforthreadlessconversation' +
                '?messageId=' + lmid)
        curl = schildren.getChildURL(cname, suffix)
        data = surllib.skoleGetURL(curl, asSoup=False, noCache=True,
                                   addTimeSuffix=True)

        try:
            jsn = json.loads(data)
        except ValueError:
            config.clog(cname, 'Kan ikke indlæse besked-listen i tråd %d %r %r'
                        % (i, tid, lmid), -1)
            continue

        msgs = jsn if tid else [jsn]

        if not isinstance(msgs, list):
            config.clog(cname, 'Beskedlisten havde et ukendt JSON-format', -1)
            continue
        for jsn in msgs[::-1]:
            mid = str(jsn.get('Id'))
            if semail.hasSentMessage(tp=SECTION, mid=(tid, mid)):
                continue

            # Generate new messages with this content
            parsed = msgFromJson(cname, jsn, tid)
            if parsed is not None:
                emsgs.append(parsed)

    return emsgs


def getMsgsForChild(cname):
    '''Find all new messages for a single child'''
    dtype = surllib.getBrowser().getState('dialogue')
    if dtype == 'conversations':
        # New more "gmail" like message view
        url = schildren.getChildURL(cname, '/messages/conversations')
        config.clog(cname, 'Kigger efter nye beskeder på %s' % url)
        bs = surllib.skoleGetURL(url, asSoup=True, noCache=True)

        return parseMessages(cname, bs)
    elif dtype == 'inbox':
        # Old message view
        msgs = []
        for tray in ['inbox', 'outbox']:
            url = schildren.getChildURL(cname, '/messages/'+tray)
            config.clog(cname, 'Kigger efter nye beskeder på %s' % url)
            bs = surllib.skoleGetURL(url, asSoup=True, noCache=True)

            msgs += parseTrayMessages(cname, bs)

        return msgs
    else:
        config.clog(cname, 'Besked-indbakke-type %r ikke understøttet'
                    % dtype, 0)
        return []


@config.Section(SECTION)
def skoleDialogue(cnames):
    'Beskeder'
    msgs = collections.OrderedDict()
    for cname in cnames:
        for msg in getMsgsForChild(cname):
            if msg.hasBeenSent():
                continue
            mid = msg.getLongMessageID()
            if mid in msgs:
                msgs[mid].addChild(cname)
            else:
                msgs[mid] = msg

    for mid, msg in list(msgs.items()):
        cname = ','.join(msg.mp['children'])
        config.clog(cname, 'Ny besked fundet: %s' % msg.mp['title'])
        msg.maybeSend()
        if msg.mp['data']['unread']:
            for cn in msg.getChildren():
                smid = msg.getMessageID().split('--')[-1]
                markMessageAsRead(cn, smid)
