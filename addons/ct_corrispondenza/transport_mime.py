"""Pure MIME builder for local QA. Does not connect to a mail server.

The caller must supply sanitized HTML from the Odoo composer, verified
attachments, and a persisted Message-ID. Store the unsigned body in drafts.
"""
from dataclasses import dataclass
from email import policy
from email.headerregistry import Address
from email.message import EmailMessage
from html import escape, unescape
import re
from uuid import uuid4


@dataclass(frozen=True)
class File:
    name: str
    mime: str
    data: bytes


@dataclass(frozen=True)
class Logo(File):
    alt: str


PLACEHOLDER = re.compile(r'\[(?:DATO DA INSERIRE|DA COMPILARE)(?:\s*:[^\]]+)?\]|\{\{[^{}]+\}\}|\$\{[^{}]+\}',re.I)
MIME = re.compile(r'[a-z0-9][a-z0-9.+-]*/[a-z0-9][a-z0-9.+-]*',re.I|re.ASCII)


def address(raw):
    if not raw or any(c in raw for c in '\n\r,;<>'):
        raise ValueError('Indirizzo singolo non valido.')
    parsed = Address(addr_spec=raw.strip())
    if not parsed.username or '.' not in parsed.domain:
        raise ValueError('Indirizzo non valido.')
    return parsed


def clean_file(file):
    if not file.name.strip() or any(c in file.name for c in '\r\n/\\\x00') or not file.data or not MIME.fullmatch(file.mime):
        raise ValueError('Allegato non valido.')
    return file.mime.lower().split('/',1)


def prepare_message(*, sender, recipient, subject, body, message_id, signature_text='', logos=(), files=()):
    if not subject.strip() or any(c in subject for c in '\r\n\x00') or not body.strip():
        raise ValueError('Oggetto o testo mancante/non valido.')
    if not re.fullmatch(r'<[^<>@\s]+@[^<>@\s]+>',message_id):
        raise ValueError('Message-ID non valido.')
    if any(PLACEHOLDER.search(unescape(value)) for value in (subject,re.sub(r'<[^>]+>','',body),signature_text)):
        raise ValueError('Completare i segnaposto prima dell’invio.')
    msg=EmailMessage(policy=policy.SMTP)
    msg['From'],msg['To'],msg['Subject'],msg['Message-ID']=address(sender),address(recipient),subject,message_id
    signature_html=''
    related=[]
    for logo in logos:
        main,sub=clean_file(logo)
        signature=logo.data
        recognized=(sub=='png' and signature.startswith(b'\x89PNG\r\n\x1a\n')) or (sub=='jpeg' and signature.startswith(b'\xff\xd8\xff'))
        if main!='image' or not recognized or not logo.alt.strip():
            raise ValueError('Ogni logo deve essere PNG o JPEG e avere un testo alternativo.')
        cid=f'{uuid4().hex}@ct-inline.invalid'
        related.append((logo,main,sub,cid))
        signature_html+=f'<img src="cid:{cid}" alt="{escape(logo.alt,quote=True)}">'
    if signature_text.strip() or related:
        signature_html='<div>'+escape(signature_text.strip()).replace('\n','<br>')+signature_html+'</div>'
    text=unescape(re.sub(r'<[^>]+>','',re.sub(r'</(?:p|div)>|<br\s*/?>','\n',body,flags=re.I)))
    if signature_text.strip(): text+='\n\n'+signature_text.strip()
    if related: text+='\n'+'\n'.join(logo.alt for logo,_,_,_ in related)
    msg.set_content(text)
    msg.add_alternative(body+signature_html,subtype='html')
    html_part=msg.get_body(preferencelist=('html',))
    for logo,main,sub,cid in related:
        html_part.add_related(logo.data,maintype=main,subtype=sub,cid=f'<{cid}>',filename=logo.name,disposition='inline')
    for file in files:
        main,sub=clean_file(file)
        msg.add_attachment(file.data,maintype=main,subtype=sub,filename=file.name)
    return msg.as_bytes()
