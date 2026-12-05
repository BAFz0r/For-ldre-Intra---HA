# -*- coding: utf-8 -*-

from . import config
import glob
import os
import json
from . import schildren
from . import semail
from . import surllib
import hashlib
import re
from datetime import datetime

SECTION = 'hwk'

DANISH_MONTHS = {
    'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4, 'maj': 5, 'jun': 6,
    'jul': 7, 'aug': 8, 'sep': 9, 'okt': 10, 'nov': 11, 'dec': 12,
}

def _parse_danish_header_date(value):
    match = re.search(r'(\d{1,2})\.\s+([A-Za-zÆØÅæøå]+)\.?\s+(\d{4})', value)
    if not match:
        return None
    month = DANISH_MONTHS.get(match.group(2).lower()[:3])
    if month is None:
        return None
    return datetime(int(match.group(3)), month, int(match.group(1))).date()



def formatHomework(cname, bs):
    '''Format the homework nicely for email'''
    # Test if there is any homework
    if not bs.select('div.sk-white-box > b'):
        return '', ''
    html = ''
    homework_checksums = set()
    # First determine if some of the homework were sent earlier
    previouslySent = set()
    for dn in semail.hasSentMessage(tp=SECTION):
        for fn in glob.glob(os.path.join(dn, '*.json')):
            try:
                jsn = json.load(open(fn))
            except ValueError:
                continue  # Simply ignore files with wrong JSON
            data = jsn.get('data')
            if data:
                previouslySent.update(data)
    # print(previouslySent)

    for li in bs.select('ul.sk-list > li'):
        # Locate header with due-dates
        header = li.find('div', 'sk-white-box').b.text
        config.clog(cname, 'Fandt lektietitel: %r' % header, 3)
        html_temp = '<b>{0}</b>'.format(header)
        html_temp += '<table border="1" cellpadding="1" cellspacing="1">'
        html_temp += '<tbody>'
        # Locate each table with homework
        table = li.find('table')
        for row in table.select('tbody tr'):
            delete_row = False
            # Loop through each cell in the row
            for cell in row.find_all(['td', 'th']):
                # Remove unneded tags
                if cell.find('span'):
                    cell.span.unwrap()
                if cell.find('div'):
                    for div in cell.find_all('div'):
                        cell.div.unwrap()
                if cell.has_attr('style'):
                    del cell['style']
                cell.string = '<br/>'.join(cell.stripped_strings)
                if cell.string == '':  # '\xa0':
                    delete_row = True
                else:
                    if '&nbsp;' in cell and not delete_row:
                        cell = cell.replace('&nbsp;', ' ')
                        # cell.content = cell_html
                    # print(cell)
            # Delete empty rowns
            if delete_row:
                row.decompose()
            else:
                cells = row.find_all(['td', 'th'], recursive=False)
                if len(cells) < 2:
                    config.clog(cname, 'Hopper lektierække over uden to kolonner', 2)
                    continue
                html_temp += (
                    '<tr style="font-size:14px">'
                    '<td style="width:173">{0}:</td>'
                    '<td style="width:717">{1}</td>'
                    '</tr>').format(
                        cells[0].get_text(strip=True),
                        cells[1].get_text(strip=True)
                )
        html_temp += '</tbody></table><br>'
        checksum = hashlib.md5(html_temp.encode('utf8')).hexdigest()
        if checksum in previouslySent:
            # hvis lektien tidligere er sendt og har due-date i dag,
            # så undlad at sende
            if re.match(r'^\D+, \d+\. \D+\. \d+:', header):
                # Måned angivet som forkortelse
                ft = '%A, %d. %b. %Y:'
            else:
                # Måned angivet fuldt ud ("Maj")
                ft = '%A, %d. %b %Y:'
            if _parse_danish_header_date(header) == datetime.today().date():
                continue
        homework_checksums.add(checksum)
        html_temp += html
        html = html_temp
    if homework_checksums.issubset(previouslySent):
        return '', ''
    else:
        return(html, homework_checksums)


def getHomework(cname, url):
    bs = surllib.skoleGetURL(url, True, noCache=True)
    return formatHomework(cname, bs)


@config.Section(SECTION)
def skoleHomework(cname):
    'Lektier'
    config.clog(cname, 'Kigger efter nye lektier')
    url = schildren.getChildURL(cname, 'item/weeklyplansandhomework/diary/')

    bs = surllib.skoleGetURL(url, True, noCache=True)

    li = bs.find_all('li', 'ccl-rwgm-column-1-2 sk-grid-priority-column')

    if li:
        for item in li:
            for a in item.find_all('a', href=True):
                url = a['href']
                bs = surllib.skoleGetURL(url, True, noCache=True)
                url = bs.find('a', id='sk-diary-notes-view-all', href=True)
                if url is None:
                    config.clog(cname, 'Kunne ikke finde link til alle lektienoter; springer over', -1)
                    continue
                url['href'] = url['href'].rstrip('/') + '/NextMonth'
                homework, homework_checksums = getHomework(cname, url['href'])
                if homework and homework_checksums:
                    wid = url['href'].split('/')[-1]  # e.g. 35-2018
                    heading = bs.find('h3')
                    title = heading.text.strip() if heading else 'Lektier'
                    msg = semail.Message(cname, SECTION, str(homework))
                    msg.setTitle(str(title))
                    msg.setMessageID(wid)
                    msg.setData(list(homework_checksums))
                    msg.maybeSend()
    else:
        if 'ikke autoriseret' in bs.text:
            config.clog(cname, 'Din skole bruger ikke lektier. '
                        "Du bør bruge '--section ,-%s'" % SECTION)
