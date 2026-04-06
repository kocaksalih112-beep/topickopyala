"""
Telegram Forum Topic Kopyalama - Userbot
"""

import asyncio
import logging
import time
import random
import tempfile
import re
from telethon import TelegramClient, events
from telethon.tl.functions.messages import ForwardMessagesRequest, EditMessageRequest
from telethon.tl.types import (
    MessageMediaWebPage, MessageEntityBlockquote,
    DocumentAttributeFilename, DocumentAttributeVideo
)
from telethon.errors import FloodWaitError
from config import API_ID, API_HASH, ADMIN_ID

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler("bot.log", encoding="utf-8"),
        logging.StreamHandler()
    ]
)
log = logging.getLogger(__name__)

DELAY_MSG        = 0.5
DELAY_ALBUM      = 1.0
FLOOD_EXTRA_WAIT = 10
BATCH_SIZE       = 200
CAPTION_TEXT     = "@ruhsal"

def make_job():
    return {
        "running"        : False,
        "stop_flag"      : False,
        "source_chat"    : None,
        "source_topic"   : None,
        "target_chat"    : None,
        "target_topic"   : None,
        "forwarded"      : 0,
        "albums"         : 0,
        "start_time"     : None,
        "total"          : 0,
        "last_msg_id"    : 0,
        "skip_count"     : 0,
        "done"           : False,
        "last_notify_id" : None,
        "mode"           : None,
    }

job = make_job()

duz_job = {
    "running"        : False,
    "stop_flag"      : False,
    "chat"           : None,
    "topic"          : None,
    "mode"           : None,
    "edited"         : 0,
    "skipped"        : 0,
    "start_time"     : None,
    "last_notify_id" : None,
}

session_data = {
    "step"        : None,
    "source_chat" : None,
    "source_topic": None,
    "target_chat" : None,
    "target_topic": None,
    "skip_first"  : 0,
    "mode"        : None,
}

duz_session = {
    "step"  : None,
    "chat"  : None,
    "topic" : None,
    "mode"  : None,
}

STEP_SRC_CHAT  = "src_chat"
STEP_SRC_TOPIC = "src_topic"
STEP_TGT_CHAT  = "tgt_chat"
STEP_TGT_TOPIC = "tgt_topic"
STEP_SKIP      = "skip"
STEP_CONFIRM   = "confirm"

DUZ_STEP_CHAT    = "duz_chat"
DUZ_STEP_TOPIC   = "duz_topic"
DUZ_STEP_CONFIRM = "duz_confirm"

KOMUTLAR = (
    "KOMUTLAR\n"
    "--------------------\n"
    "/copy            - Kopyala, caption @ruhsal alinti yap\n"
    "/copy1           - Kopyala, caption sil (captionsuz)\n"
    "/copy2           - Kopyala, caption oldugu gibi koru\n"
    "/copytmz         - Kopyala, @ ve LOOTFLIX temizle, @ruhsal ekle\n"
    "/copyiletikapali - Indir/yukle, caption orijinal\n"
    "/dur             - Kopyalamayi durdur\n"
    "/devam           - Kaldigi yerden devam\n"
    "/iptal           - Tamamen sifirla\n"
    "/durum           - Anlik durum\n"
    "/duzenle         - Mevcut captionlari @ruhsal yap\n"
    "/duzenletmz      - Mevcut captionlari temizle, @ruhsal ekle\n"
    "/durduzenle      - Duzenlemeyi durdur\n"
    "/yardim          - Bu liste\n"
    "--------------------"
)

client = TelegramClient(
    "session", API_ID, API_HASH,
    connection_retries = 5,
    retry_delay        = 5,
)

def elapsed(start):
    if not start:
        return "-"
    secs = int(time.time() - start)
    m, s = divmod(secs, 60)
    h, m = divmod(m, 60)
    if h: return f"{h}s {m}dk {s}sn"
    if m: return f"{m}dk {s}sn"
    return f"{s}sn"

def reset_job():
    global job
    job = make_job()

def reset_duz_job():
    duz_job.update({
        "running"        : False,
        "stop_flag"      : False,
        "chat"           : None,
        "topic"          : None,
        "mode"           : None,
        "edited"         : 0,
        "skipped"        : 0,
        "start_time"     : None,
        "last_notify_id" : None,
    })

def make_caption_ruhsal():
    text     = CAPTION_TEXT
    entities = [MessageEntityBlockquote(offset=0, length=len(text))]
    return text, entities

def normalize_text(text):
    text = text.lower()
    text = text.replace("\u0131", "i")
    text = text.replace("\u0130", "i")
    text = text.replace("0", "o")
    text = text.replace("1", "i")
    text = text.replace("3", "e")
    text = text.replace("4", "a")
    text = text.replace("5", "s")
    text = text.replace("@", "a")
    text = re.sub(r"[^a-z]", "", text)
    return text

def contains_lootflix(text):
    normalized = normalize_text(text)
    if "lootflix" in normalized:
        return True
    if re.search(r"l+o+o+t.*f+l+i+x", normalized):
        return True
    return False

def should_remove_line(line):
    stripped = line.strip()
    if not stripped:
        return True
    if stripped.startswith("@"):
        return True
    if contains_lootflix(stripped):
        return True
    return False

def clean_caption(original):
    cap_text = CAPTION_TEXT
    cap_ent  = [MessageEntityBlockquote(offset=0, length=len(cap_text))]

    if not original or not original.strip():
        return cap_text, cap_ent

    lines = original.split("\n")
    cleaned = []
    for line in lines:
        if not should_remove_line(line):
            cleaned.append(line)

    cleaned_text = "\n".join(cleaned).strip()

    if cleaned_text:
        full_text = cleaned_text + "\n\n" + cap_text
        ruhsal_offset = len(cleaned_text.encode("utf-16-le")) // 2 + 2
        entities = [MessageEntityBlockquote(offset=ruhsal_offset, length=len(cap_text))]
        return full_text, entities
    else:
        return cap_text, cap_ent

async def safe_respond(event, text):
    while True:
        try:
            await event.respond(text)
            return
        except FloodWaitError as e:
            wait = e.seconds + FLOOD_EXTRA_WAIT
            log.warning(f"Respond flood: {wait}sn")
            await asyncio.sleep(wait)
        except Exception as e:
            log.error(f"Respond hatasi: {e}")
            return

async def safe_send_message(target, text):
    while True:
        try:
            sent = await client.send_message(target, text)
            return sent
        except FloodWaitError as e:
            wait = e.seconds + FLOOD_EXTRA_WAIT
            log.warning(f"Mesaj flood: {wait}sn")
            await asyncio.sleep(wait)
        except Exception as e:
            log.error(f"Mesaj gonderilemedi: {e}")
            return None

async def notify(text):
    try:
        if job["last_notify_id"]:
            try:
                await client.delete_messages(ADMIN_ID, job["last_notify_id"])
            except Exception:
                pass
        sent = await safe_send_message(ADMIN_ID, text)
        if sent:
            job["last_notify_id"] = sent.id
    except Exception as e:
        log.error(f"Notify hatasi: {e}")

async def notify_permanent(text):
    await safe_send_message(ADMIN_ID, text)
    job["last_notify_id"] = None

async def duz_notify(text):
    try:
        if duz_job["last_notify_id"]:
            try:
                await client.delete_messages(ADMIN_ID, duz_job["last_notify_id"])
            except Exception:
                pass
        sent = await safe_send_message(ADMIN_ID, text)
        if sent:
            duz_job["last_notify_id"] = sent.id
    except Exception as e:
        log.error(f"Duz notify hatasi: {e}")

async def duz_notify_permanent(text):
    await safe_send_message(ADMIN_ID, text)
    duz_job["last_notify_id"] = None

async def smart_delay(base):
    delay = base + random.uniform(0.2, 0.6)
    await asyncio.sleep(delay)

async def flood_wait(e):
    wait = e.seconds + FLOOD_EXTRA_WAIT
    await notify(f"Flood! {wait}sn bekliyorum...")
    await asyncio.sleep(wait)
    await notify_permanent("Flood bitti, devam ediyorum...")

def get_file_name(msg):
    try:
        from telethon.tl.types import MessageMediaDocument
        if isinstance(msg.media, MessageMediaDocument):
            for attr in msg.media.document.attributes:
                if isinstance(attr, DocumentAttributeFilename):
                    return attr.file_name
    except Exception:
        pass
    return None

def is_video(msg):
    try:
        from telethon.tl.types import MessageMediaDocument
        if isinstance(msg.media, MessageMediaDocument):
            for attr in msg.media.document.attributes:
                if isinstance(attr, DocumentAttributeVideo):
                    return True
    except Exception:
        pass
    return False

def get_video_attrs(msg):
    try:
        from telethon.tl.types import MessageMediaDocument
        if isinstance(msg.media, MessageMediaDocument):
            for attr in msg.media.document.attributes:
                if isinstance(attr, DocumentAttributeVideo):
                    return attr.w, attr.h, attr.duration
    except Exception:
        pass
    return None, None, None

async def get_thumbnail(msg, tmpdir):
    try:
        from telethon.tl.types import MessageMediaDocument
        if isinstance(msg.media, MessageMediaDocument):
            doc = msg.media.document
            if doc.thumbs:
                return await client.download_media(msg.media, file=tmpdir, thumb=-1)
    except Exception as e:
        log.warning(f"Thumbnail alinamadi: {e}")
    return None

async def send_single(tgt_chat, tgt_topic, msg, mode, src_chat=None):
    kwargs = dict(silent=True)
    if tgt_topic:
        kwargs["reply_to"] = tgt_topic

    has_media = msg.media and not isinstance(msg.media, MessageMediaWebPage)

    if mode == "copy":
        if not has_media:
            while True:
                try:
                    return await client(ForwardMessagesRequest(
                        from_peer   = await client.get_input_entity(src_chat),
                        id          = [msg.id],
                        to_peer     = await client.get_input_entity(tgt_chat),
                        drop_author = True,
                        silent      = True,
                        top_msg_id  = tgt_topic if tgt_topic else None,
                    ))
                except FloodWaitError as e:
                    await flood_wait(e)
                except Exception as e:
                    log.warning(f"Forward basarisiz: {e}")
                    return None
        else:
            cap_text, cap_ent = make_caption_ruhsal()
            while True:
                try:
                    return await client.send_file(
                        tgt_chat,
                        file                = msg.media,
                        caption             = cap_text,
                        formatting_entities = cap_ent,
                        **kwargs,
                    )
                except FloodWaitError as e:
                    await flood_wait(e)
                except Exception as e:
                    log.warning(f"Medya gonderilemedi: {e}")
                    return None

    elif mode == "copy1":
        if not has_media:
            while True:
                try:
                    return await client(ForwardMessagesRequest(
                        from_peer   = await client.get_input_entity(src_chat),
                        id          = [msg.id],
                        to_peer     = await client.get_input_entity(tgt_chat),
                        drop_author = True,
                        silent      = True,
                        top_msg_id  = tgt_topic if tgt_topic else None,
                    ))
                except FloodWaitError as e:
                    await flood_wait(e)
                except Exception as e:
                    log.warning(f"Forward basarisiz: {e}")
                    return None
        else:
            while True:
                try:
                    return await client.send_file(
                        tgt_chat,
                        file    = msg.media,
                        caption = "",
                        **kwargs,
                    )
                except FloodWaitError as e:
                    await flood_wait(e)
                except Exception as e:
                    log.warning(f"Medya gonderilemedi: {e}")
                    return None

    elif mode == "copy2":
        while True:
            try:
                return await client(ForwardMessagesRequest(
                    from_peer   = await client.get_input_entity(src_chat),
                    id          = [msg.id],
                    to_peer     = await client.get_input_entity(tgt_chat),
                    drop_author = True,
                    silent      = True,
                    top_msg_id  = tgt_topic if tgt_topic else None,
                ))
            except FloodWaitError as e:
                await flood_wait(e)
            except Exception as e:
                log.warning(f"Forward basarisiz: {e}")
                return None

    elif mode == "copytmz":
        if not has_media:
            while True:
                try:
                    return await client(ForwardMessagesRequest(
                        from_peer   = await client.get_input_entity(src_chat),
                        id          = [msg.id],
                        to_peer     = await client.get_input_entity(tgt_chat),
                        drop_author = True,
                        silent      = True,
                        top_msg_id  = tgt_topic if tgt_topic else None,
                    ))
                except FloodWaitError as e:
                    await flood_wait(e)
                except Exception as e:
                    log.warning(f"Forward basarisiz: {e}")
                    return None
        else:
            cap_text, cap_ent = clean_caption(msg.message)
            while True:
                try:
                    return await client.send_file(
                        tgt_chat,
                        file                = msg.media,
                        caption             = cap_text,
                        formatting_entities = cap_ent,
                        **kwargs,
                    )
                except FloodWaitError as e:
                    await flood_wait(e)
                except Exception as e:
                    log.warning(f"Medya gonderilemedi: {e}")
                    return None

    elif mode == "copyiletikapali":
        caption  = msg.message or ""
        entities = msg.entities or None

        if not has_media:
            while True:
                try:
                    return await client.send_message(
                        tgt_chat,
                        message             = caption,
                        formatting_entities = entities,
                        link_preview        = isinstance(msg.media, MessageMediaWebPage),
                        **kwargs,
                    )
                except FloodWaitError as e:
                    await flood_wait(e)
                except Exception as e:
                    log.warning(f"Mesaj gonderilemedi: {e}")
                    return None
        else:
            fname = get_file_name(msg)
            video = is_video(msg)
            while True:
                try:
                    with tempfile.TemporaryDirectory() as tmpdir:
                        path = await client.download_media(msg, file=tmpdir)
                        if not path:
                            return None
                        if video:
                            w, h, duration = get_video_attrs(msg)
                            thumb = await get_thumbnail(msg, tmpdir)
                            return await client.send_file(
                                tgt_chat,
                                file                = path,
                                caption             = caption,
                                formatting_entities = entities,
                                thumb               = thumb,
                                supports_streaming  = True,
                                video_note          = False,
                                attributes          = [DocumentAttributeVideo(
                                    duration           = duration or 0,
                                    w                  = w or 0,
                                    h                  = h or 0,
                                    supports_streaming = True,
                                )],
                                **kwargs,
                            )
                        elif fname:
                            return await client.send_file(
                                tgt_chat,
                                file                = path,
                                caption             = caption,
                                formatting_entities = entities,
                                force_document      = True,
                                attributes          = [DocumentAttributeFilename(file_name=fname)],
                                **kwargs,
                            )
                        else:
                            return await client.send_file(
                                tgt_chat,
                                file                = path,
                                caption             = caption,
                                formatting_entities = entities,
                                **kwargs,
                            )
                except FloodWaitError as e:
                    await flood_wait(e)
                except Exception as e:
                    log.warning(f"Indir/yukle basarisiz: {e}")
                    return None

async def send_album(tgt_chat, tgt_topic, album, mode, src_chat=None):
    kwargs = dict(silent=True)
    if tgt_topic:
        kwargs["reply_to"] = tgt_topic

    if mode == "copy":
        cap_text, cap_ent = make_caption_ruhsal()
        captions = [cap_text] + [""] * (len(album) - 1)
        while True:
            try:
                return await client.send_file(
                    tgt_chat,
                    file                = [m.media for m in album],
                    caption             = captions,
                    formatting_entities = cap_ent,
                    **kwargs,
                )
            except FloodWaitError as e:
                await flood_wait(e)
            except Exception as e:
                log.warning(f"Album toplu basarisiz, teker deneniyor: {e}")
                results = []
                for i, msg in enumerate(album):
                    try:
                        s = await client.send_file(
                            tgt_chat,
                            file                = msg.media,
                            caption             = cap_text if i == 0 else "",
                            formatting_entities = cap_ent if i == 0 else None,
                            **kwargs,
                        )
                        results.append(s)
                        await asyncio.sleep(0.3)
                    except Exception as e2:
                        log.warning(f"Album tek atlandi: {e2}")
                return results if results else None

    elif mode == "copy1":
        captions = [""] * len(album)
        while True:
            try:
                return await client.send_file(
                    tgt_chat,
                    file    = [m.media for m in album],
                    caption = captions,
                    **kwargs,
                )
            except FloodWaitError as e:
                await flood_wait(e)
            except Exception as e:
                log.warning(f"Album basarisiz: {e}")
                return None

    elif mode == "copy2":
        while True:
            try:
                return await client(ForwardMessagesRequest(
                    from_peer   = await client.get_input_entity(src_chat),
                    id          = [m.id for m in album],
                    to_peer     = await client.get_input_entity(tgt_chat),
                    drop_author = True,
                    silent      = True,
                    top_msg_id  = tgt_topic if tgt_topic else None,
                ))
            except FloodWaitError as e:
                await flood_wait(e)
            except Exception as e:
                log.warning(f"Album forward basarisiz: {e}")
                return None

    elif mode == "copytmz":
        cap_text, cap_ent = clean_caption(album[0].message)
        captions = [cap_text] + [""] * (len(album) - 1)
        while True:
            try:
                return await client.send_file(
                    tgt_chat,
                    file                = [m.media for m in album],
                    caption             = captions,
                    formatting_entities = cap_ent,
                    **kwargs,
                )
            except FloodWaitError as e:
                await flood_wait(e)
            except Exception as e:
                log.warning(f"Album copytmz basarisiz, teker deneniyor: {e}")
                results = []
                for i, msg in enumerate(album):
                    try:
                        s = await client.send_file(
                            tgt_chat,
                            file                = msg.media,
                            caption             = cap_text if i == 0 else "",
                            formatting_entities = cap_ent if i == 0 else None,
                            **kwargs,
                        )
                        results.append(s)
                        await asyncio.sleep(0.3)
                    except Exception as e2:
                        log.warning(f"Album tek atlandi: {e2}")
                return results if results else None

    elif mode == "copyiletikapali":
        captions = []
        for i, msg in enumerate(album):
            captions.append(msg.message if i == 0 else "")
        entities = album[0].entities if album[0].entities else None

        while True:
            try:
                with tempfile.TemporaryDirectory() as tmpdir:
                    paths = []
                    for msg in album:
                        path = await client.download_media(msg, file=tmpdir)
                        if path:
                            paths.append(path)
                        await asyncio.sleep(0.3)
                    if paths:
                        return await client.send_file(
                            tgt_chat,
                            file                = paths,
                            caption             = captions,
                            formatting_entities = entities,
                            **kwargs,
                        )
                    return None
            except FloodWaitError as e:
                await flood_wait(e)
            except Exception as e:
                log.warning(f"Album indir/yukle basarisiz: {e}")
                return None

async def process_batch(batch, src_chat, tgt_chat, tgt_topic, mode):
    grouped   = {}
    ordered   = []
    seen_gids = set()

    for msg in batch:
        if msg.grouped_id:
            gid = msg.grouped_id
            if gid not in grouped:
                grouped[gid] = []
            grouped[gid].append(msg)
            if gid not in seen_gids:
                seen_gids.add(gid)
                ordered.append(("album", gid))
        else:
            ordered.append(("single", msg))

    for item in ordered:
        if job["stop_flag"]:
            return False

        kind = item[0]

        try:
            if kind == "single":
                msg  = item[1]
                sent = await send_single(tgt_chat, tgt_topic, msg, mode, src_chat)
                if sent:
                    job["forwarded"]  += 1
                    job["last_msg_id"] = msg.id
                else:
                    job["skip_count"] += 1
                    job["last_msg_id"] = msg.id

                if job["forwarded"] > 0 and job["forwarded"] % 100 == 0:
                    await notify(
                        f"Devam ediyor...\n"
                        f"Iletilen: {job['forwarded']} mesaj\n"
                        f"Gecen sure: {elapsed(job['start_time'])}"
                    )
                    await asyncio.sleep(5)
                else:
                    await smart_delay(DELAY_MSG)

            elif kind == "album":
                gid   = item[1]
                album = grouped[gid]
                sent  = await send_album(tgt_chat, tgt_topic, album, mode, src_chat)
                if sent:
                    job["forwarded"]  += len(album)
                    job["albums"]     += 1
                    job["last_msg_id"] = album[-1].id
                else:
                    job["skip_count"] += len(album)
                    job["last_msg_id"] = album[-1].id

                if job["forwarded"] > 0 and job["forwarded"] % 100 == 0:
                    await asyncio.sleep(5)
                else:
                    await smart_delay(DELAY_ALBUM)

        except Exception as e:
            log.error(f"Hata: {e}")
            await asyncio.sleep(3)

    return True

async def do_copy_async():
    src_chat  = job["source_chat"]
    src_topic = job["source_topic"]
    tgt_chat  = job["target_chat"]
    tgt_topic = job["target_topic"]
    mode      = job["mode"]

    mode_names = {
        "copy"           : "Caption @ruhsal",
        "copy1"          : "Captionsuz",
        "copy2"          : "Orijinal caption",
        "copytmz"        : "Temizle + @ruhsal",
        "copyiletikapali": "Indir/Yukle",
    }

    await notify_permanent(
        f"Kopyalama basladi!\n"
        f"Kaynak: {src_chat} / topic: {src_topic or 'yok'}\n"
        f"Hedef: {tgt_chat} / topic: {tgt_topic or 'yok'}\n"
        f"Mod: {mode_names.get(mode, mode)}\n\n"
        f"Durdurmak icin: /dur"
    )

    last_notify_time = time.time()
    min_id = job["last_msg_id"]

    iter_kwargs = dict(reverse=True, min_id=min_id)
    if src_topic:
        iter_kwargs["reply_to"] = src_topic

    batch = []

    async for msg in client.iter_messages(src_chat, **iter_kwargs):
        if job["stop_flag"]:
            job["running"] = False
            await notify_permanent(
                f"Durduruldu!\n"
                f"Iletilen: {job['forwarded']} mesaj\n"
                f"Atlanan: {job['skip_count']} mesaj\n"
                f"Gecen sure: {elapsed(job['start_time'])}\n\n"
                f"Devam icin: /devam"
            )
            return

        batch.append(msg)
        job["total"] += 1

        if len(batch) >= BATCH_SIZE:
            devam = await process_batch(batch, src_chat, tgt_chat, tgt_topic, mode)
            batch = []

            if not devam:
                job["running"] = False
                await notify_permanent(
                    f"Durduruldu!\n"
                    f"Iletilen: {job['forwarded']} mesaj\n"
                    f"Atlanan: {job['skip_count']} mesaj\n"
                    f"Gecen sure: {elapsed(job['start_time'])}\n\n"
                    f"Devam icin: /devam"
                )
                return

            if time.time() - last_notify_time > 60:
                await notify(
                    f"Devam ediyor...\n"
                    f"Iletilen: {job['forwarded']} mesaj\n"
                    f"Atlanan: {job['skip_count']} mesaj\n"
                    f"Gecen sure: {elapsed(job['start_time'])}"
                )
                last_notify_time = time.time()

    if batch:
        await process_batch(batch, src_chat, tgt_chat, tgt_topic, mode)

    sure = elapsed(job["start_time"])
    job["running"] = False
    job["done"]    = True

    await notify_permanent(
        f"KOPYALAMA TAMAMLANDI!\n"
        f"--------------------\n"
        f"Iletilen mesaj : {job['forwarded']}\n"
        f"Album grubu    : {job['albums']}\n"
        f"Atlanan mesaj  : {job['skip_count']}\n"
        f"Toplam sure    : {sure}\n"
        f"--------------------\n\n"
        f"Baska bir kopyalama icin komut yaz."
    )

async def do_duzenle_async():
    chat  = duz_job["chat"]
    topic = duz_job["topic"]
    mode  = duz_job["mode"]

    await duz_notify_permanent(
        f"Duzenleme basladi!\n"
        f"Grup: {chat} / topic: {topic or 'yok'}\n"
        f"Mod: {mode}\n\n"
        f"Durdurmak icin: /durduzenle"
    )

    last_notify_time = time.time()

    iter_kwargs = dict(reverse=True)
    if topic:
        iter_kwargs["reply_to"] = topic

    async for msg in client.iter_messages(chat, **iter_kwargs):
        if duz_job["stop_flag"]:
            duz_job["running"] = False
            await duz_notify_permanent(
                f"Duzenleme durduruldu!\n"
                f"Duzenlenen: {duz_job['edited']} mesaj\n"
                f"Atlanan: {duz_job['skipped']} mesaj\n"
                f"Gecen sure: {elapsed(duz_job['start_time'])}"
            )
            return

        if not msg.media or isinstance(msg.media, MessageMediaWebPage):
            duz_job["skipped"] += 1
            continue

        if mode == "duzenle":
            cap_text, cap_ent = make_caption_ruhsal()
            if msg.message == cap_text:
                duz_job["skipped"] += 1
                continue
        elif mode == "duzenletmz":
            cap_text, cap_ent = clean_caption(msg.message)
            if cap_text == msg.message:
                duz_job["skipped"] += 1
                continue

        while True:
            try:
                await client(EditMessageRequest(
                    peer     = await client.get_input_entity(chat),
                    id       = msg.id,
                    message  = cap_text,
                    entities = cap_ent,
                ))
                duz_job["edited"] += 1
                await smart_delay(0.5)
                break
            except FloodWaitError as e:
                wait = e.seconds + FLOOD_EXTRA_WAIT
                await duz_notify(f"Flood! {wait}sn bekliyorum...")
                await asyncio.sleep(wait)
                await duz_notify_permanent("Flood bitti, devam ediyorum...")
            except Exception as e:
                log.warning(f"Duzenleme basarisiz mesaj {msg.id}: {e}")
                duz_job["skipped"] += 1
                break

        if time.time() - last_notify_time > 60:
            await duz_notify(
                f"Duzenleniyor...\n"
                f"Duzenlenen: {duz_job['edited']} mesaj\n"
                f"Gecen sure: {elapsed(duz_job['start_time'])}"
            )
            last_notify_time = time.time()

    sure = elapsed(duz_job["start_time"])
    duz_job["running"] = False

    await duz_notify_permanent(
        f"DUZENLEME TAMAMLANDI!\n"
        f"--------------------\n"
        f"Duzenlenen: {duz_job['edited']} mesaj\n"
        f"Atlanan: {duz_job['skipped']} mesaj\n"
        f"Toplam sure: {sure}\n"
        f"--------------------"
    )

async def start_copy_session(event, mode):
    if job["running"]:
        await safe_respond(event, "Zaten calisiyor! Durdurmak icin /dur")
        return
    session_data.update({
        "step"        : STEP_SRC_CHAT,
        "source_chat" : None,
        "source_topic": None,
        "target_chat" : None,
        "target_topic": None,
        "skip_first"  : 0,
        "mode"        : mode,
    })
    await safe_respond(event,
        f"Yeni kopyalama ({mode})\n\n"
        f"1. Kaynak grubun ID'sini yaz:\n"
        f"(Ornek: -1001234567890)"
    )

async def start_duz_session(event, mode):
    if duz_job["running"]:
        await safe_respond(event, "Zaten duzenleme calisiyor! Durdurmak icin /durduzenle")
        return
    duz_session.update({
        "step"  : DUZ_STEP_CHAT,
        "chat"  : None,
        "topic" : None,
        "mode"  : mode,
    })
    await safe_respond(event,
        f"Caption Duzenleme ({mode})\n\n"
        f"1. Hedef grubun ID'sini yaz:\n"
        f"(Ornek: -1001234567890)"
    )

@client.on(events.NewMessage(from_users=ADMIN_ID))
async def handler(event):
    text = event.raw_text.strip()

    if text == "/yardim":
        await safe_respond(event, f"Merhaba!\n\n{KOMUTLAR}")

    elif text == "/durum":
        if job["running"]:
            await safe_respond(event,
                f"Su an calisiyor [{job['mode']}]\n"
                f"Iletilen: {job['forwarded']} mesaj\n"
                f"Atlanan: {job['skip_count']} mesaj\n"
                f"Gecen sure: {elapsed(job['start_time'])}\n\n"
                f"Durdurmak icin: /dur"
            )
        elif job["last_msg_id"] and not job["done"]:
            await safe_respond(event,
                f"Duraklatilmis [{job['mode']}]\n"
                f"Iletilen: {job['forwarded']} mesaj\n"
                f"Atlanan: {job['skip_count']} mesaj\n\n"
                f"Devam icin: /devam\n"
                f"Sifirlamak icin: /iptal"
            )
        else:
            await safe_respond(event, f"Bosta\n\n{KOMUTLAR}")

    elif text == "/dur":
        if not job["running"]:
            await safe_respond(event, "Calisan islem yok.")
            return
        job["stop_flag"] = True
        await safe_respond(event, "Durdurma istegi gonderildi...")

    elif text == "/durduzenle":
        if not duz_job["running"]:
            await safe_respond(event, "Calisan duzenleme yok.")
            return
        duz_job["stop_flag"] = True
        await safe_respond(event, "Duzenleme durdurma istegi gonderildi...")

    elif text == "/devam":
        if job["running"]:
            await safe_respond(event, "Zaten calisiyor!")
            return
        if not job["last_msg_id"] or job["done"]:
            await safe_respond(event, "Devam edilecek islem yok.\n/copy ile yeniden basla.")
            return
        await safe_respond(event,
            f"Devam ediliyor [{job['mode']}]...\n"
            f"Onceki oturumda iletilen: {job['forwarded']} mesaj"
        )
        job["running"]    = True
        job["stop_flag"]  = False
        job["start_time"] = time.time()
        asyncio.create_task(do_copy_async())

    elif text == "/iptal":
        if job["running"]:
            job["stop_flag"] = True
            await asyncio.sleep(1)
        reset_job()
        session_data["step"] = None
        await safe_respond(event, f"Her sey sifirlanidi.\n\n{KOMUTLAR}")

    elif text == "/copy":
        await start_copy_session(event, "copy")

    elif text == "/copy1":
        await start_copy_session(event, "copy1")

    elif text == "/copy2":
        await start_copy_session(event, "copy2")

    elif text == "/copytmz":
        await start_copy_session(event, "copytmz")

    elif text == "/copyiletikapali":
        await start_copy_session(event, "copyiletikapali")

    elif text == "/duzenle":
        await start_duz_session(event, "duzenle")

    elif text == "/duzenletmz":
        await start_duz_session(event, "duzenletmz")

    elif duz_session.get("step") is not None:
        step = duz_session["step"]

        if step == DUZ_STEP_CHAT:
            try:
                cid   = int(text)
                chat  = await client.get_entity(cid)
                title = getattr(chat, "title", str(cid))
                duz_session["chat"] = cid
                duz_session["step"] = DUZ_STEP_TOPIC
                await safe_respond(event,
                    f"Hedef grup: {title}\n\n"
                    f"2. Topic ID'sini yaz:\n"
                    f"Topic yoksa: yok yaz"
                )
            except Exception as e:
                await safe_respond(event, f"Hata: {e}\n\nTekrar dene:")

        elif step == DUZ_STEP_TOPIC:
            if text.lower() in ("yok", "0", "-"):
                duz_session["topic"] = None
            else:
                try:
                    duz_session["topic"] = int(text)
                except ValueError:
                    await safe_respond(event, "Sadece sayi gir veya yok yaz. Tekrar:")
                    return
            duz_session["step"] = DUZ_STEP_CONFIRM
            await safe_respond(event,
                f"OZET\n"
                f"--------------------\n"
                f"Grup  : {duz_session['chat']}\n"
                f"Topic : {duz_session['topic'] or 'yok'}\n"
                f"Mod   : {duz_session['mode']}\n"
                f"--------------------\n\n"
                f"evet - basla\n"
                f"hayir - iptal"
            )

        elif step == DUZ_STEP_CONFIRM:
            if text.lower() in ("evet", "e", "yes", "y", "ok"):
                duz_session["step"] = None
                duz_job.update({
                    "running"        : True,
                    "stop_flag"      : False,
                    "chat"           : duz_session["chat"],
                    "topic"          : duz_session["topic"],
                    "mode"           : duz_session["mode"],
                    "edited"         : 0,
                    "skipped"        : 0,
                    "start_time"     : time.time(),
                    "last_notify_id" : None,
                })
                await safe_respond(event, "Duzenleme basliyor!")
                asyncio.create_task(do_duzenle_async())
            elif text.lower() in ("hayir", "h", "no", "n"):
                duz_session["step"] = None
                await safe_respond(event, f"Iptal.\n\n{KOMUTLAR}")
            else:
                await safe_respond(event, "evet veya hayir yaz:")

    elif session_data["step"] is not None:
        step = session_data["step"]

        if step == STEP_SRC_CHAT:
            try:
                cid   = int(text)
                chat  = await client.get_entity(cid)
                title = getattr(chat, "title", str(cid))
                session_data["source_chat"] = cid
                session_data["step"] = STEP_SRC_TOPIC
                await safe_respond(event,
                    f"Kaynak grup: {title}\n\n"
                    f"2. Kaynak topic ID'sini yaz:\n"
                    f"Topic yoksa: yok yaz"
                )
            except Exception as e:
                await safe_respond(event, f"Hata: {e}\n\nTekrar dene:")

        elif step == STEP_SRC_TOPIC:
            if text.lower() in ("yok", "0", "-"):
                session_data["source_topic"] = None
            else:
                try:
                    session_data["source_topic"] = int(text)
                except ValueError:
                    await safe_respond(event, "Sadece sayi gir veya yok yaz. Tekrar:")
                    return
            session_data["step"] = STEP_TGT_CHAT
            await safe_respond(event,
                f"Kaynak topic: {session_data['source_topic'] or 'yok'}\n\n"
                f"3. Hedef grubun ID'sini yaz:"
            )

        elif step == STEP_TGT_CHAT:
            try:
                cid   = int(text)
                chat  = await client.get_entity(cid)
                title = getattr(chat, "title", str(cid))
                session_data["target_chat"] = cid
                session_data["step"] = STEP_TGT_TOPIC
                await safe_respond(event,
                    f"Hedef grup: {title}\n\n"
                    f"4. Hedef topic ID'sini yaz:\n"
                    f"Topic yoksa: yok yaz"
                )
            except Exception as e:
                await safe_respond(event, f"Hata: {e}\n\nTekrar dene:")

        elif step == STEP_TGT_TOPIC:
            if text.lower() in ("yok", "0", "-"):
                session_data["target_topic"] = None
            else:
                try:
                    session_data["target_topic"] = int(text)
                except ValueError:
                    await safe_respond(event, "Sadece sayi gir veya yok yaz. Tekrar:")
                    return
            session_data["step"] = STEP_SKIP
            await safe_respond(event,
                f"Hedef topic: {session_data['target_topic'] or 'yok'}\n\n"
                f"5. Kac mesaji atlayarak baslasin?\n"
                f"Bastan: 0 yaz\n"
                f"10000den sonra: 10000 yaz"
            )

        elif step == STEP_SKIP:
            try:
                skip = int(text)
                session_data["skip_first"] = skip
                session_data["step"] = STEP_CONFIRM
                src = await client.get_entity(session_data["source_chat"])
                tgt = await client.get_entity(session_data["target_chat"])
                await safe_respond(event,
                    f"OZET - Onayliyor musun?\n"
                    f"--------------------\n"
                    f"Kaynak : {getattr(src, 'title', '?')}\n"
                    f"Grup   : {session_data['source_chat']}\n"
                    f"Topic  : {session_data['source_topic'] or 'yok'}\n\n"
                    f"Hedef  : {getattr(tgt, 'title', '?')}\n"
                    f"Grup   : {session_data['target_chat']}\n"
                    f"Topic  : {session_data['target_topic'] or 'yok'}\n\n"
                    f"Atlanacak: {skip} mesaj\n"
                    f"Mod: {session_data['mode']}\n"
                    f"--------------------\n\n"
                    f"evet - basla\n"
                    f"hayir - iptal"
                )
            except ValueError:
                await safe_respond(event, "Sadece sayi gir. Tekrar:")

        elif step == STEP_CONFIRM:
            if text.lower() in ("evet", "e", "yes", "y", "ok"):
                session_data["step"] = None
                skip = session_data["skip_first"]

                last_id = 0
                if skip > 0:
                    await safe_send_message(ADMIN_ID, f"Ilk {skip} mesaj atlaniyor, lutfen bekle...")
                    count = 0
                    iter_kw = dict(reverse=True)
                    if session_data["source_topic"]:
                        iter_kw["reply_to"] = session_data["source_topic"]
                    async for m in client.iter_messages(session_data["source_chat"], **iter_kw):
                        count += 1
                        last_id = m.id
                        if count >= skip:
                            break

                job.update({
                    "source_chat"    : session_data["source_chat"],
                    "source_topic"   : session_data["source_topic"],
                    "target_chat"    : session_data["target_chat"],
                    "target_topic"   : session_data["target_topic"],
                    "forwarded"      : 0,
                    "albums"         : 0,
                    "last_msg_id"    : last_id,
                    "total"          : 0,
                    "skip_count"     : 0,
                    "done"           : False,
                    "last_notify_id" : None,
                    "mode"           : session_data["mode"],
                })
                job["running"]    = True
                job["stop_flag"]  = False
                job["start_time"] = time.time()
                await safe_send_message(ADMIN_ID,
                    f"Basliyor! {skip} mesaj atlandi.\n"
                    f"/dur ile durdurabilirsin."
                )
                asyncio.create_task(do_copy_async())
            elif text.lower() in ("hayir", "h", "no", "n"):
                session_data["step"] = None
                await safe_respond(event, f"Iptal.\n\n{KOMUTLAR}")
            else:
                await safe_respond(event, "evet veya hayir yaz:")

async def main():
    await client.start()
    me = await client.get_me()
    log.info(f"Userbot basladi: {me.first_name} (@{me.username})")
    print(f"Userbot calisiyor: {me.first_name}")
    print("Durdurmak icin Ctrl+C")
    await client.run_until_disconnected()

if __name__ == "__main__":
    asyncio.run(main())