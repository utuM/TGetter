"""Telegram media helpers: media types, file names, sizes,
chunked parallel download, and the shared progress counters."""

import asyncio
import math
import os
import re
import threading
from dataclasses import dataclass

from telethon import utils
from telethon.tl.types import (DocumentAttributeAudio, DocumentAttributeFilename, DocumentAttributeSticker,
                               DocumentAttributeVideo, MessageExtendedMedia, MessageExtendedMediaPreview,
                               MessageMediaDocument, MessageMediaPaidMedia, MessageMediaPhoto, PhotoSize,
                               PhotoSizeProgressive)


try:
    import cryptg  # noqa: F401
    HAS_CRYPTG = True
except ImportError:
    HAS_CRYPTG = False

MAX_ATTEMPTS = 3
# 512 KB is the largest request size that upload.getFile accepts.
REQUEST_SIZE = 512 * 1024
# Smaller files are downloaded in one piece, because splitting them adds overhead and gains nothing.
CHUNKED_MIN_SIZE = 10 * 1024 * 1024
KIND_LABELS = {
    'photo': 'Photos',
    'video': 'Videos, GIFs, round videos',
    'audio': 'Audio, voice messages',
    'other': 'Other files, stickers',
}
NAMING_LABELS = {'id': 'Message ID', 'original': 'ID + file name'}


def make_safe_name(name, fallback='chat'):
    # Windows does not allow these characters in file names, or a trailing dot or space.
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', name).strip(' .')
    return name[:150] or fallback



def get_dialog_kind(dialog):
    if dialog.is_user:
        return 'user'
    if dialog.is_group:
        return 'group'
    return 'channel'



def classify(media):
    """Returns 'photo' | 'video' | 'audio' | 'other', or None if there is nothing to download."""
    if isinstance(media, MessageMediaPhoto):
        return 'photo' if media.photo else None
    if isinstance(media, MessageMediaDocument):
        doc = media.document
        if doc is None or not hasattr(doc, 'attributes'):
            return None
        attrs = doc.attributes
        if any(isinstance(a, DocumentAttributeSticker) for a in attrs):
            return 'other'
        if any(isinstance(a, DocumentAttributeVideo) for a in attrs):
            return 'video'
        if any(isinstance(a, DocumentAttributeAudio) for a in attrs):
            return 'audio'
        mime = doc.mime_type or ''
        for prefix, kind in (('image/', 'photo'), ('video/', 'video'), ('audio/', 'audio')):
            if mime.startswith(prefix):
                return kind
        return 'other'
    return None



def media_size(media):
    if isinstance(media, MessageMediaDocument):
        return getattr(media.document, 'size', 0) or 0
    if isinstance(media, MessageMediaPhoto) and media.photo:
        best = 0
        for s in getattr(media.photo, 'sizes', []):
            if isinstance(s, PhotoSize):
                best = max(best, s.size)
            elif isinstance(s, PhotoSizeProgressive):
                best = max(best, max(s.sizes or [0]))
        return best
    return 0



def extract_media(msg):
    """Yields (index, media). index is None for ordinary media and the position for paid media.
    media is None for paid media the account has not bought."""
    m = msg.media
    # msg.photo can be set on the service message about a chat photo change, even
    # though it has no media, so the attachment type is checked directly.
    if isinstance(m, (MessageMediaPhoto, MessageMediaDocument)):
        yield None, m
    elif isinstance(m, MessageMediaPaidMedia):
        for i, extended in enumerate(m.extended_media):
            if isinstance(extended, MessageExtendedMedia):
                yield i, extended.media
            elif isinstance(extended, MessageExtendedMediaPreview):
                yield i, None



def build_filename(msg_id, index, media, naming):
    base = f'{msg_id}' if index is None else f'{msg_id}_{index}'
    if naming == 'original' and isinstance(media, MessageMediaDocument):
        for a in media.document.attributes:
            if isinstance(a, DocumentAttributeFilename) and a.file_name:
                return f'{base}_{make_safe_name(a.file_name, "file")}'
    return base + utils.get_extension(media)



async def download_chunked(client, document, path, parts, progress_callback):
    size = document.size
    block_count = math.ceil(size / REQUEST_SIZE)
    blocks_per_part = math.ceil(block_count / parts)
    received = 0

    # The file is created at full size up front so each chunk can write its own region.
    with open(path, 'wb') as f:
        f.truncate(size)

    async def fetch_part(first_block, last_block):
        nonlocal received
        pos = first_block * REQUEST_SIZE
        # Telegram requires the upload.getFile offset to be a multiple of the request size.
        chunks = client.iter_download(document, offset=pos, request_size=REQUEST_SIZE,
                                      limit=last_block - first_block, file_size=size)
        with open(path, 'r+b') as f:
            async for chunk in chunks:
                f.seek(pos)
                f.write(chunk)
                pos += len(chunk)
                received += len(chunk)
                progress_callback(received, size)

    await asyncio.gather(*(
        fetch_part(first, min(first + blocks_per_part, block_count))
        for first in range(0, block_count, blocks_per_part)
    ))



@dataclass
class Item:
    entity: object
    label: str
    msg_id: int
    index: object
    media: object
    out_dir: str
    filename: str
    size: int
    kind: str = ''
    date: object = None
    exists: bool = False

    @property
    def path(self):
        return os.path.join(self.out_dir, self.filename)



class Progress:
    """Shared between the asyncio thread (writes) and the GUI thread (reads)."""

    def __init__(self):
        self.lock = threading.Lock()
        self.reset()

    def reset(self):
        self.phase = 'idle'          # idle | scan | download | done | stopped | cancelled
        self.scan_text = ''
        self.files_total = 0
        self.ok = 0
        self.errors = 0
        self.skipped = 0
        self.stopped = 0             # files not started because "Finish current & stop" was pressed
        self.bytes_total = 0
        self.bytes_finished = 0
        self.transferred = 0         # only ever grows; used to measure speed
        self.active = {}             # key -> [chat, file, cur, total, started]
        self.finished = []           # files that ended in this run (ok or failed), oldest first
        self.start_time = None
        self.end_time = None
