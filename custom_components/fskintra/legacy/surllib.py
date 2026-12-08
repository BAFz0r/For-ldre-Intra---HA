# -*- coding: utf-8 -*-

import urllib.parse
import http.cookiejar
import datetime
import mechanize
import hashlib
import os
import re
import sys
import time
import urllib.request, urllib.parse, urllib.error
import urllib.request, urllib.error, urllib.parse
import urllib.parse

from . import config
from . import sbs4
from . import pgConfirm
from ..errors import FskintraAuthenticationError, FskintraConnectionError, FskintraParsingError


def absurl(url):
    if url and url[0] != '/':
        return url

    return 'https://%s%s' % (config.options.hostname, url)


def unienc(value):
    """Return text suitable for Python 3 form and URL encoding."""
    if isinstance(value, bytes):
        return value.decode('utf-8', 'replace')
    return str(value)


class Browser(mechanize.Browser):
    def __init__(self):
        mechanize.Browser.__init__(self)

        # Cookie Jar
        self._cj = http.cookiejar.LWPCookieJar()
        self.set_cookiejar(self._cj)

        # Browser options
        self.set_handle_equiv(True)
        # self.set_handle_gzip(True)
        self.set_handle_redirect(True)
        self.set_handle_referer(True)
        self.set_handle_robots(False)

        # Follows refresh 0 but does not hang on refresh > 0
        self.set_handle_refresh(mechanize._http.HTTPRefreshProcessor(),
                                max_time=60)

        # Want debugging messages?
        if False:
            self.set_debug_http(True)
            self.set_debug_redirects(True)
            self.set_debug_responses(True)

        # User-Agent
        self.addheaders = [
            ('User-agent', 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10.6; '
             'rv:5.0.1) Gecko/20100101 Firefox/5.0.1'),
            ('Accept', 'text/html,application/xhtml+xml,application/xml;'
             'q=0.9,*/*;q=0.8')]

        # Browser-state (not including cookies)
        self.state = {
            'index': None,
            'dialogue': None,
            'lastUpdateTime': None,
            'lastUpdateURL': None,
            'header': [],
        }
        self.firstPass = True

        # Load browser state
        sfn = self._browser_state_filename()
        if os.path.isfile(sfn):
            if not config.options.skipcache:
                config.log('Henter tidligere browsertilstand fra %s' % sfn, 2)
                self._cj.load(sfn, True, True)
                for st in open(sfn).read().strip().split('\n'):
                    sp = st.split()
                    if st.startswith('# fskintra: ') and len(sp) == 4:
                        self.state[sp[-2]] = sp[-1]
                    if st.startswith('# fskintra-header: '):
                        _, header = st.split(': ', 1)
                        k, v = header.split(': ')
                        self.state['header'].append((k, v))
                if self.state['header']:
                    self.addheaders = self.state['header']
            else:
                config.log('Indlæser ikke tidligere browsertilstand '
                           'fra %s pga --skipcache' % sfn)

    def _browser_state_filename(self):
        fn = '%s-%s.state' % (config.options.hostname, config.options.username)
        return os.path.join(config.options.cachedir, fn)

    def saveState(self):
        sfn = self._browser_state_filename()
        self._cj.save(sfn, ignore_discard=True, ignore_expires=True)
        fd = open(sfn, 'a')
        for (k, v) in sorted(self.state.items()):
            if v:
                if k == 'header':
                    for k, v in v:
                        fd.write('# fskintra-header: %s: %s\n' % (k, v))
                    pass
                else:
                    fd.write('# fskintra: %s %s\n' % (k, v))
        fd.close()

    def open(self, url, *args, **aargs):
        ofp, self.firstPass = self.firstPass, False
        if type(url) in [str, str]:
            furl = url
        else:
            furl = url.get_full_url()
        config.log('Browser.open == %s' % furl, 4)
        resp = mechanize.Browser.open(self, url, *args, **aargs)
        surl = resp.geturl()
        config.log('Browser.open => %s' % surl, 4)
        self.firstPass = ofp
        if ofp and re.match('.*/parent/[0-9]*/[^/]*/Index', surl):
            self.state['index'] = absurl(surl)
            for a in br.links(text_regex=re.compile('Besked')):
                dt = a.url.split('/')[-1]
                if dt:
                    self.state['dialogue'] = dt
                    if dt in ['conversations', 'inbox']:
                        break

        self.saveState()
        return resp

    def getState(self, key):
        return self.state.get(key)

    def setState(self, key, value):
        assert(type(value) == str)
        self.state[key] = value.strip()
        if not self.state[key]:
            del self.state[key]


def getBrowser():
    '''Get the currently used browser instance'''
    global _browser
    if _browser is None:
        _browser = Browser()
    _browser.set_handle_equiv(False)
    return _browser


_browser = None
_skole_login_done = False


def skoleLogin():
    'Login to the ForældreIntra website'
    global _skole_login_done
    global br, resp, data
    if _skole_login_done:
        return _skole_login_done

    br = getBrowser()
    config.log('Login', 2)

    config.log('Log ind på ForældreIntra')
    url = absurl('/Account/IdpLogin')
    if br.getState('index'):
        url = br.getState('index')
        config.log('Genbruger sidst kendte forside URL %s' % url, 2)
    else:
        config.log('Logger på via %s' % url, 2)

    try:
        resp = br.open(url)
    except urllib.error.HTTPError as e:
        config.log('skoleLogin: Kan ikke logge på ForældreIntra?', -1)
        config.log('skoleLogin: URL: %s' % url, -1)
        config.log('skoleLogin: Fejlkode: %d' % e.code, -1)
        if e.code == 404 and not br.getState('index'):
            # Login tried at the default URL
            config.log('skoleLogin: Bruger du det rette `hostname` til det '
                       'nye ForældreIntra i konfigurationsfilen?', -1)

        config.log('skoleLogin: Check at URLen er rigtig '
                   'og prøv evt. igen senere', -1)
        raise FskintraAuthenticationError('Loginforløbet blev afvist eller kunne ikke fortsætte')

    N = 15
    visited_urls = set()
    for round in range(N):  # try at most N times before failing
        url = resp.geturl()
        if url in visited_urls:
            raise FskintraAuthenticationError('Login endte i et redirect-loop ved %s' % url)
        visited_urls.add(url)
        data = resp.read()
        if isinstance(data, bytes):
            data = data.decode("utf-8", "replace")
        config.log('Log ind skridt %d/%d: %s' % (round + 1, N, url), 3)

        forms = list(br.forms())
        if len(forms) == 1:
            br.form = forms[0]

        if url.endswith('/ConfirmContacts'):
            # Confirm contact details
            config.log('Bekræfter kontaktoplysninger på %s' % url, 1)
            pgConfirm.skoleConfirm(sbs4.beautify(data))
            # Click "Bekræft"
            for form in br.forms():
                if form.attrs.get('action').endswith('/Confirm'):
                    br.form = form
                    break
            else:
                config.log('Kunne ikke bekræfte kontaktoplysninger på %s'
                           % url, -1)
                raise FskintraAuthenticationError('Loginforløbet blev afvist eller kunne ikke fortsætte')
            resp = br.submit(nr=0)
            continue

        if url == br.getState('index') and data:
            # we are fine / logged in
            config.log('Succesfuldt log ind til %s' % url, 2)
            _skole_login_done = sbs4.beautify(data)
            return _skole_login_done

        if len(forms) == 1 and (
                '/sso/ssocomplete' in url or
                re.search('<form[^>]*name=.relay.', data)):
            # One of the intermediate small pages on the way
            resp = br.submit()
            continue

        if url.startswith('https://login.emu.dk/'):
            config.log('Uni-login med brugernavn %r' %
                       config.options.username, 3)

            if 'forkert brugernavn' in data.lower():
                config.log('Log ind giver en fejlmeddelse -- '
                           'har du angivet korrekt kodeord?')
                config.log('Check konfigurationsfilen, angiv evt. nyt '
                           'kodeord med --password eller --config ELLER '
                           'prøv igen senere...', -2)
                raise FskintraAuthenticationError('Loginforløbet blev afvist eller kunne ikke fortsætte')

            assert(config.options.logintype != 'alm')  # This must be uni login
            for form in br.forms():
                if form.attrs.get('id') == 'pwd':
                    br.form = form
                    break
            else:
                config.log('Kunne ikke finde logind formular på %s' % url, -1)
                config.log('Måske er Javascript logind beskyttelse '
                           'slået til? Prøv igen senere eller se '
                           'https://svalgaard.github.io/fskintra/'
                           'troubleshooting', -1)
                raise FskintraAuthenticationError('Loginforløbet blev afvist eller kunne ikke fortsætte')
            br['user'] = config.options.username
            br['pass'] = config.options.password
            resp = br.submit()
            continue

        if urllib.parse.urlparse(resp.geturl()).path == '/Account/IdpLogin':
            if 'ikke adgang' in data:
                config.log('Log ind giver en fejlmeddelse -- '
                           'har du angivet korrekt kodeord?')
                config.log('Check konfigurationsfilen, angiv evt. nyt '
                           'kodeord med --password eller --config ELLER '
                           'prøv igen senere...', -2)
                raise FskintraAuthenticationError('Loginforløbet blev afvist eller kunne ikke fortsætte')

            # This is the main login page
            if config.options.logintype != 'alm':
                # UNI-login
                links = list(br.links(url_regex=re.compile(
                    '.*RedirectToUniLogin.*')))
                if not links:
                    config.log('Kan IKKE finde LOG PÅ MED UNILOGIN '
                               'linket på siden?', -1)
                    raise FskintraAuthenticationError('Loginforløbet blev afvist eller kunne ikke fortsætte')
                config.log('Går videre til uni-login', 3)
                resp = br.follow_link(links[0])
                continue
            else:
                config.log('Bruger alm. login med brugernavn %r' %
                           config.options.username, 3)
                # "Ordinary login"
                try:
                    br['UserName'] = config.options.username
                    br['Password'] = config.options.password
                except mechanize.ControlNotFoundError:
                    config.log('Kan IKKE finde ALM LOGIN på siden.', -1)
                    config.log('Skal du måske bruge unilogin i stedet?', -1)
                    raise FskintraAuthenticationError('Loginforløbet blev afvist eller kunne ikke fortsætte')

                resp = br.submit()
                continue
        break

    config.log('skoleLogin: Kan ikke logge på ForældreIntra?', -1)
    config.log('skoleLogin: Vi var nået til flg URL', -1)
    config.log('skoleLogin: %s' % url, -1)
    config.log('skoleLogin: Check at URLen er rigtig '
               'og prøv evt. igen senere', -1)
    raise FskintraAuthenticationError('Login kunne ikke gennemføres efter %d trin' % N)


def url2cacheFileName(url, postData):
    """
    Returnerer filstien til den cachefil, der hører til
    en bestemt URL og eventuelle POST-data.
    """

    # Sørg for at URL altid er en streng
    if isinstance(url, bytes):
        url = url.decode("utf-8", errors="replace")

    elif not isinstance(url, str):
        url = str(url)

    # Medtag POST-data i cacheidentifikationen
    if postData is not None:

        if isinstance(postData, bytes):
            postData = postData.decode(
                "utf-8",
                errors="replace"
            )

        elif not isinstance(postData, str):
            postData = str(postData)

        url += postData

    # Parse URL
    up = urllib.parse.urlparse(url)

    # Konverter URL-sti til lokal filsti
    p = urllib.request.url2pathname(up.path)

    # Python 3 returnerer allerede str
    p = p.replace("\ufffd", "_")

    # Opbyg cachefilens sti
    parts = [
        config.options.cachedir,
        up.scheme,
        up.netloc,
        p[1:] + ".cache"
    ]

    # Håndter query-parametre
    if up.query:

        qq = ""

        az = re.compile(r"[^0-9a-zA-Z]")

        query_parameters = urllib.parse.parse_qs(
            up.query
        )

        for key, values in sorted(query_parameters.items()):

            encoded_values = []

            for value in [key] + values:

                encoded_value = az.sub(
                    lambda match: hex(
                        ord(match.group(0))
                    ),
                    value
                )

                encoded_values.append(encoded_value)

            qq += "_" + "-".join(encoded_values)

        # Undgå meget lange filnavne
        if len(qq) > 32:

            qq = "_" + hashlib.md5(
                qq.encode("utf-8")
            ).hexdigest()

        parts[-1] += qq

    # Sammensæt filstien
    cache_filename = os.path.join(*parts)

    cache_filename = cache_filename.replace(
        "\\",
        "/"
    )

    return cache_filename


def skoleGetURL(url, asSoup=False, noCache=False, postData=None, addTimeSuffix=False):
    """
    Henter data fra ForældreIntra.

    Returnerer enten:
    - bytes med sidens indhold
    - BeautifulSoup med sidens indhold

    Understøtter caching og POST-requests.
    """

    # --------------------------------------------------
    # 1. Håndter tom URL
    # --------------------------------------------------

    if not url:
        data = b""

        if asSoup:
            soup = sbs4.beautify(data)
            soup.cachedate = datetime.date.today()
            soup.cacheage = 0

            return soup

        return data

    # --------------------------------------------------
    # 2. Normaliser URL til str
    # --------------------------------------------------

    if isinstance(url, bytes):
        url = url.decode("utf-8")

    elif not isinstance(url, str):
        url = str(url)

    # --------------------------------------------------
    # 3. Konverter relativ URL til absolut URL
    # --------------------------------------------------

    if url.startswith("/"):
        url = absurl(url)

    # absurl() skal returnere en almindelig streng
    if isinstance(url, bytes):
        url = url.decode("utf-8")

    uurl = url

    # --------------------------------------------------
    # 4. Håndter POST-data
    # --------------------------------------------------

    if isinstance(postData, dict):
        encoded_data = {}

        for key, value in postData.items():

            if isinstance(key, bytes):
                key = key.decode("utf-8")

            if isinstance(value, bytes):
                value = value.decode("utf-8")

            encoded_data[str(key)] = str(value)

        postData = urllib.parse.urlencode(encoded_data)

    elif isinstance(postData, bytes):
        postData = postData.decode("utf-8")

    # Behold None som None
    # Det er vigtigt for GET-requests.

    # --------------------------------------------------
    # 5. Find cachefil
    # --------------------------------------------------

    lfn = url2cacheFileName(url, postData)

    # --------------------------------------------------
    # 6. Kontrollér cachealder
    # --------------------------------------------------

    if (
        isinstance(noCache, (int, float))
        and not isinstance(noCache, bool)
        and os.path.isfile(lfn)
    ):

        age = (
            time.time() - os.path.getmtime(lfn)
        ) / (24.0 * 3600)

        if age > noCache:

            config.log(
                "skoleGetURL: Cache er for gammel for %s"
                % uurl,
                2
            )

            noCache = True

        else:
            noCache = False

    # --------------------------------------------------
    # 7. Forsøg at hente fra cache
    # --------------------------------------------------

    use_cache = (
        os.path.isfile(lfn)
        and not noCache
        and not config.options.skipcache
    )

    if use_cache:

        config.log(
            "skoleGetURL: Henter fra cache %s"
            % uurl,
            2
        )

        config.log(
            "skoleGetURL: %r"
            % lfn,
            2
        )

        with open(lfn, "rb") as cache_file:
            data = cache_file.read()

        cache_timestamp = os.path.getmtime(lfn)

    # --------------------------------------------------
    # 8. Hent siden fra ForældreIntra
    # --------------------------------------------------

    else:

        request_url = url

        if addTimeSuffix:

            timestamp = str(
                int(time.time() * 1000)
            )

            if "?" in request_url:
                request_url += "&_=" + timestamp

            else:
                request_url += "?_=" + timestamp

        # Encode URL korrekt
        qurl = urllib.parse.quote(
            request_url,
            safe=":/?=&%"
        )

        config.log(
            "skoleGetURL: Prøver at hente %s"
            % qurl,
            2
        )

        # Sørg for at vi er logget ind
        skoleLogin()

        browser = getBrowser()

        # --------------------------------------------------
        # 9. Konverter POST-data til bytes
        # --------------------------------------------------

        request_data = None

        if postData is not None:

            if isinstance(postData, str):
                request_data = postData.encode("utf-8")

            elif isinstance(postData, bytes):
                request_data = postData

        # --------------------------------------------------
        # 10. Udfør HTTP-request
        # --------------------------------------------------

        response = browser.open(
            qurl,
            request_data
        )

        data = response.read()

        # --------------------------------------------------
        # 11. Gem resultat i cache
        # --------------------------------------------------

        cache_directory = os.path.dirname(lfn)

        if cache_directory:
            os.makedirs(
                cache_directory,
                exist_ok=True
            )

        with open(lfn, "wb") as cache_file:
            cache_file.write(data)

        cache_timestamp = os.path.getmtime(lfn)

        config.log(
            "skoleGetURL: Gemmer siden i filen %r"
            % lfn,
            2
        )

    # --------------------------------------------------
    # 12. Returnér BeautifulSoup hvis ønsket
    # --------------------------------------------------

    if asSoup:

        soup = sbs4.beautify(data)

        soup.url = url

        soup.cachedate = datetime.date.fromtimestamp(
            cache_timestamp
        )

        soup.cacheage = (
            time.time() - cache_timestamp
        ) / (24.0 * 3600)

        return soup

    # --------------------------------------------------
    # 13. Returnér rå data
    # --------------------------------------------------

    return data
