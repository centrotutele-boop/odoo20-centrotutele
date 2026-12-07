"""Dedicated, synchronous correspondence transports. No retries or Odoo relay."""

import base64
import http.client
import json
import re
import smtplib
import ssl
from email import policy
from email.headerregistry import Address
from email.parser import BytesParser
from pathlib import Path
from urllib.parse import urlencode


_PEC = 'centrotutele@pec.it'
_GMAIL = 'centrotutele@gmail.com'
_SENDERS = {'pec': _PEC, 'gmail': _GMAIL, 'email': _GMAIL}
_PEC_SECRET = Path('C:/Users/centr/.hermes_crm/pec_centrotutele_pec_it.txt')
_GMAIL_SHARED = Path('C:/Users/centr/AppData/Local/hermes/google_token.json')
_GMAIL_DEDICATED = Path('C:/Users/centr/.hermes_crm/gmail_centrotutele_oauth.json')
_GMAIL_SCOPES = ('https://www.googleapis.com/auth/gmail.send',
                 'https://www.googleapis.com/auth/gmail.compose',
                 'https://www.googleapis.com/auth/gmail.modify',
                 'https://mail.google.com/')
_GMAIL_PATH = '/gmail/v1/users/centrotutele%40gmail.com/messages/send'
_TIMEOUT = 30
_HTTP_ERRORS = (OSError, http.client.HTTPException, ValueError)


class BeforeDelivery(Exception):
    """The provider did not accept the message."""

    def __init__(self, *_ignored):
        super().__init__('Invio non accettato.')


class UncertainDelivery(Exception):
    """Acceptance is unknown; do not retry automatically."""

    def __init__(self, *_ignored):
        super().__init__('Esito invio incerto. Non reinviare automaticamente.')


def sender(channel):
    """Return the fixed mailbox for a supported channel."""
    if not isinstance(channel, str) or channel not in _SENDERS:
        raise BeforeDelivery()
    return _SENDERS[channel]


def _address_key(address):
    return address.username, address.domain.lower()


def _validate(from_address, recipient, message_bytes):
    # The caller builds and checks the content. Here we verify the single
    # envelope, reject alternate routing headers, and never regenerate MIME.
    if (not isinstance(recipient, str) or not recipient.isascii()
            or not recipient or any(not 33 <= ord(c) <= 126 or c in '<>,;"\\' for c in recipient)
            or not isinstance(message_bytes, bytes) or b'\x00' in message_bytes
            or b'\n\n' not in message_bytes.replace(b'\r\n', b'\n')
            or b'\r' in message_bytes.replace(b'\r\n', b'')):
        raise BeforeDelivery()
    try:
        destination = Address(addr_spec=recipient)
        if not destination.username or '.' not in destination.domain or destination.addr_spec != recipient:
            raise BeforeDelivery()
        message = BytesParser(policy=policy.default).parsebytes(message_bytes)
        if (any(part.defects for part in message.walk())
                or any(name.lower() in {'cc', 'bcc', 'apparently-to', 'sender'}
                       or name.lower().startswith('resent-') for name in message.keys())):
            raise BeforeDelivery()
        for name, expected in (('From', Address(addr_spec=from_address)), ('To', destination)):
            headers = message.get_all(name, [])
            if len(headers) != 1:
                raise BeforeDelivery()
            header = headers[0]
            if (header.defects or len(header.addresses) != 1
                    or any(group.display_name is not None for group in header.groups)
                    or _address_key(header.addresses[0]) != _address_key(expected)):
                raise BeforeDelivery()
    except (ValueError, TypeError, IndexError):
        raise BeforeDelivery() from None


def _close(connection):
    try:
        connection.close()
    except OSError:
        # A local shutdown failure cannot alter a received provider reply.
        pass


def _pec_connect():
    password = _PEC_SECRET.read_text(encoding='utf-8-sig').rstrip('\r\n')
    if not password or any(c in password for c in '\r\n\x00'):
        raise BeforeDelivery()
    smtp = smtplib.SMTP_SSL('smtps.pec.aruba.it', 465, timeout=_TIMEOUT,
                           context=ssl.create_default_context())
    try:
        smtp.login(_PEC, password)
    except (OSError, ValueError):
        _close(smtp)
        raise
    return smtp


def check_pec():
    """Authenticate with Aruba without submitting mail; return None on success."""
    try:
        smtp = _pec_connect()
    except (OSError, ValueError):
        raise BeforeDelivery() from None
    _close(smtp)


def _send_pec(recipient, message_bytes):
    # Normalize line endings for the SMTP wire, then apply RFC 5321 transparency.
    wire = message_bytes.replace(b'\r\n', b'\n').replace(b'\n', b'\r\n')
    wire = re.sub(rb'(?m)^\.', b'..', wire)
    if not wire.endswith(b'\r\n'):
        wire += b'\r\n'
    data_started = False
    smtp = None
    try:
        smtp = _pec_connect()
        options = ()
        if not wire.isascii():
            if not smtp.has_extn('8bitmime'):
                raise BeforeDelivery()
            options = ('BODY=8BITMIME',)
        if smtp.mail(_PEC, options)[0] != 250 or smtp.rcpt(recipient)[0] not in (250, 251, 252):
            raise BeforeDelivery()
        if smtp.docmd('DATA')[0] != 354:
            raise BeforeDelivery()
        data_started = True
        smtp.send(wire + b'.\r\n')
        code, _ = smtp.getreply()
        if code == 250:
            return None
        if 400 <= code < 600:
            raise BeforeDelivery()
        raise UncertainDelivery()
    except (OSError, ValueError):
        if data_started:
            raise UncertainDelivery() from None
        raise BeforeDelivery() from None
    finally:
        if smtp is not None:
            _close(smtp)


def _scope_set(value):
    if isinstance(value, str):
        return set(value.split())
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return set(value)
    return set()


def _gmail_grant():
    for path in (_GMAIL_SHARED, _GMAIL_DEDICATED):
        try:
            config = json.loads(path.read_text(encoding='utf-8-sig'))
        except (OSError, ValueError):
            continue
        if not isinstance(config, dict) or config.get('type', 'authorized_user') != 'authorized_user':
            continue
        if config.get('account') not in (None, '', _GMAIL):
            continue
        fields = {name: config.get(name) for name in ('client_id', 'client_secret', 'refresh_token')}
        if not all(isinstance(value, str) and value.strip() for value in fields.values()):
            continue
        scopes = _scope_set(config.get('scopes', config.get('scope')))
        for scope in _GMAIL_SCOPES:
            if scope in scopes:
                # OAuth refresh may only request scopes already granted. Use
                # gmail.send if present, otherwise the narrowest granted send-capable scope.
                return dict(fields, grant_type='refresh_token', scope=scope)
    raise BeforeDelivery()


def _https(host):
    # http.client never follows redirects and doesn't read proxy settings.
    return http.client.HTTPSConnection(host, 443, timeout=_TIMEOUT, context=ssl.create_default_context())


def _response_object(reply):
    data = json.loads(reply.read(65537))
    if not isinstance(data, dict):
        raise ValueError('Invalid response')
    return data


def _gmail_access_token():
    grant = _gmail_grant()
    conn = None
    try:
        conn = _https('oauth2.googleapis.com')
        conn.request('POST', '/token', body=urlencode(grant).encode('ascii'),
                     headers={'Content-Type': 'application/x-www-form-urlencoded', 'Accept': 'application/json'})
        reply = conn.getresponse()
        if reply.status != 200:
            raise BeforeDelivery()
        data = _response_object(reply)
        token = data.get('access_token')
        if (not isinstance(token, str) or not re.fullmatch(r'[A-Za-z0-9._~+/-]+=*', token)
                or not isinstance(data.get('token_type'), str) or data['token_type'].lower() != 'bearer'
                or ('scope' in data and not _scope_set(data['scope']).intersection(_GMAIL_SCOPES))):
            raise BeforeDelivery()
        return token
    except _HTTP_ERRORS:
        raise BeforeDelivery() from None
    finally:
        if conn is not None:
            _close(conn)


def _send_gmail(message_bytes):
    token = _gmail_access_token()
    payload = json.dumps({'raw': base64.urlsafe_b64encode(message_bytes).decode('ascii')}).encode('ascii')
    conn = None
    started = False
    try:
        conn = _https('gmail.googleapis.com')
        conn.connect()  # DNS/TLS failure before any Gmail request is definitive.
        started = True
        conn.request('POST', _GMAIL_PATH, body=payload,
                     headers={'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json',
                              'Accept': 'application/json'})
        reply = conn.getresponse()
        if reply.status in (400, 401, 403, 404, 405, 411, 413, 415, 422, 429):
            raise BeforeDelivery()
        if reply.status != 200:
            raise UncertainDelivery()
        provider_id = _response_object(reply).get('id')
        if not isinstance(provider_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,256}', provider_id):
            raise UncertainDelivery()
        return provider_id
    except _HTTP_ERRORS:
        if started:
            raise UncertainDelivery() from None
        raise BeforeDelivery() from None
    finally:
        if conn is not None:
            _close(conn)


def send(channel, recipient, message_bytes):
    """Send caller-built MIME once; return a provider ID if available."""
    from_address = sender(channel)
    _validate(from_address, recipient, message_bytes)
    if channel == 'pec':
        return _send_pec(recipient, message_bytes)
    return _send_gmail(message_bytes)
