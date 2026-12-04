"""Read text conversations from Meta account and encrypted-history exports."""
import json
import re
import zipfile
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path, PurePosixPath

from languages import tr


def readable(value, legacy):
    text = value if isinstance(value, str) else ''
    if legacy:
        try:
            return text.encode('latin1').decode('utf8')
        except UnicodeError:
            pass
    return text


@contextmanager
def documents(path):
    path = Path(path)
    if path.suffix.lower() == '.json':
        yield [(path.name, path.stat().st_size, path.read_bytes)]
    else:
        with zipfile.ZipFile(path) as archive:
            yield [(entry.filename, entry.file_size, lambda entry=entry: archive.read(entry))
                   for entry in archive.infolist() if entry.filename.lower().endswith('.json')]


def thread_key(name):
    path = PurePosixPath(name)
    if re.fullmatch(r'message(?:_\d+)?\.json', path.name, re.I):
        return str(path.parent)
    return name


def list_zip(path):
    threads = {}
    with documents(path) as entries:
        for name, size, read in entries:
            doc = json.loads(read())
            if not isinstance(doc, dict) or not isinstance(doc.get('messages'), list):
                continue
            key = thread_key(name)
            rows = doc['messages']
            legacy = any('sender_name' in m for m in rows if isinstance(m, dict))
            title = readable(doc.get('title') or doc.get('threadName') or doc.get('conversationName'), legacy)
            if not title:
                title = PurePosixPath(key).stem if key != '.' else PurePosixPath(name).stem
            thread = threads.setdefault(key, [key, name, 0, title, set()])
            thread[2] += size
            for person in doc.get('participants') or []:
                label = readable(person.get('name') if isinstance(person, dict) else person, legacy)
                if label:
                    thread[4].add(label)
            for msg in rows:
                if isinstance(msg,dict):
                    sender = readable(msg.get('sender_name') or msg.get('senderName'), legacy)
                    if sender:
                        thread[4].add(sender)
    if not threads:
        raise ValueError(tr('Nema Messenger razgovora u JSON formatu.', 'No Messenger JSON conversations found.', 'Δεν βρέθηκαν συνομιλίες Messenger JSON.'))
    return [(*item[:4], ', '.join(sorted(item[4]))) for item in threads.values()]


def local_time(message):
    raw = message.get('timestamp_ms', message.get('timestamp'))
    try:
        value = float(raw)
        if 'timestamp_ms' in message or abs(value) >= 100000000000:
            value /= 1000
        return datetime.fromtimestamp(value).astimezone()
    except (TypeError, ValueError, OverflowError, OSError):
        try:
            return datetime.fromisoformat(str(raw).replace('Z', '+00:00')).astimezone()
        except (ValueError, OverflowError, OSError):
            return None


def load_conversation(path, key):
    records = []
    with documents(path) as entries:
        for name, _, read in entries:
            if thread_key(name) != key:
                continue
            for msg in json.loads(read())['messages']:
                if not isinstance(msg, dict):
                    continue
                legacy = 'sender_name' in msg
                sender = readable(msg.get('sender_name') or msg.get('senderName'), legacy)
                body = readable(msg.get('content', msg.get('text')), legacy)
                when = local_time(msg)
                row = (when.strftime('%Y-%m-%d') if when else '',
                       when.strftime('%H:%M:%S') if when else '', sender, '', body, body, '')
                records.append((when.timestamp() if when else float('-inf'), row))
    records.sort(key=lambda item: item[0])
    return [row for _, row in records], ''
