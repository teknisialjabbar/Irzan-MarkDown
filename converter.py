import os
import re
import tempfile
from urllib.parse import parse_qs, urlparse

import tiktoken
from markitdown import MarkItDown
from youtube_transcript_api import YouTubeTranscriptApi


def count_tokens(text: str) -> int:
    """Menghitung estimasi jumlah token AI menggunakan tiktoken."""
    if not text:
        return 0
    try:
        encoding = tiktoken.get_encoding("cl100k_base")
        return len(encoding.encode(text))
    except Exception:
        # Cadangan sederhana jika encoder tidak tersedia offline
        return max(1, len(text) // 4)


def sanitize_filename(name: str) -> str:
    """Membersihkan nama file agar aman disimpan di Windows/Mac."""
    base = os.path.splitext(name)[0]
    cleaned = re.sub(r"[^a-zA-Z0-9_\-\s]", "", base).strip()
    cleaned = re.sub(r"\s+", "_", cleaned)
    return cleaned or "dokumen_irzanmd"


def compact_markdown_table_line(line: str) -> str:
    """Memadatkan baris tabel Markdown agar hemat spasi dan token."""
    stripped = line.strip()
    if not (stripped.startswith("|") and stripped.endswith("|")):
        return line

    cells = [cell.strip() for cell in stripped.split("|")[1:-1]]
    compacted_cells = []
    for cell in cells:
        # Jika ini baris pemisah header tabel seperti :--- atau ----
        if re.fullmatch(r":?-{2,}:?", cell):
            left = ":" if cell.startswith(":") else ""
            right = ":" if cell.endswith(":") else ""
            compacted_cells.append(f"{left}---{right}")
        else:
            compacted_cells.append(cell)
    return "|" + "|".join(compacted_cells) + "|"


def optimize_markdown(
    text: str,
    compact_tables: bool = True,
    remove_images: bool = True,
    remove_extra_newlines: bool = True,
) -> str:
    """Membersihkan dan memadatkan teks Markdown untuk menghemat token AI."""
    if not text:
        return ""

    # 1. Hapus karakter tak terlihat dan samakan format baris baru
    cleaned = text.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = re.sub(r"[\u200b\u200c\u200d\ufeff\x0c]", "", cleaned)

    # 2. Hapus gambar base64 (sering menghabiskan ribuan token sia-sia)
    if remove_images:
        cleaned = re.sub(
            r"!\[([^\]]*)\]\(data:image/[^)]+\)",
            r"[Gambar: \1]",
            cleaned,
        )
        # Hapus tag gambar kosong yang tidak memiliki deskripsi
        cleaned = re.sub(r"!\[\]\([^)]*\)", "", cleaned)

    # 3. Rapikan setiap baris (hapus spasi berlebih & padatkan tabel)
    processed_lines = []
    for line in cleaned.split("\n"):
        line = line.rstrip()
        if compact_tables and line.strip().startswith("|") and line.strip().endswith("|"):
            line = compact_markdown_table_line(line)
        else:
            # Pertahankan indentasi awal (untuk list/kode), padatkan spasi di tengah kalimat
            leading_spaces = len(line) - len(line.lstrip(" "))
            body = re.sub(r"[ \t]{2,}", " ", line.lstrip(" "))
            line = (" " * min(leading_spaces, 4)) + body
        processed_lines.append(line)

    cleaned = "\n".join(processed_lines)

    # 4. Pangkas baris kosong berlebih (maksimal 1 baris kosong antar paragraf)
    if remove_extra_newlines:
        cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)

    return cleaned.strip()


def add_ai_header(content: str, title: str, source_type: str, token_count: int) -> str:
    """Menambahkan metadata ringkas di bagian atas agar AI langsung paham konteks."""
    header = (
        f"---\n"
        f"sumber: {title}\n"
        f"tipe: {source_type}\n"
        f"estimasi_token: {token_count}\n"
        f"---\n\n"
    )
    return header + content


def convert_file_to_md(uploaded_file, options: dict) -> dict:
    """Mengonversi file PDF, Word, Excel, PPT, CSV, atau TXT menjadi Markdown."""
    original_name = uploaded_file.name
    ext = os.path.splitext(original_name)[1].lower()

    # Simpan sementara ke disk agar MarkItDown dapat membaca ekstensi file
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=ext) as tmp_file:
            tmp_file.write(uploaded_file.getvalue())
            tmp_path = tmp_file.name

        md_engine = MarkItDown()
        result = md_engine.convert(tmp_path)
        raw_text = (result.text_content or "").strip()

        if not raw_text:
            raw_text = (
                f"> Catatan: Tidak ada teks yang dapat diekstrak dari `{original_name}`. "
                f"Jika ini adalah file PDF hasil scan/foto, dokumen memerlukan proses OCR terlebih dahulu."
            )

        optimized_text = optimize_markdown(
            raw_text,
            compact_tables=options.get("compact_tables", True),
            remove_images=options.get("remove_images", True),
            remove_extra_newlines=options.get("remove_extra_newlines", True),
        )

        raw_tokens = count_tokens(raw_text)
        opt_tokens = count_tokens(optimized_text)

        final_text = optimized_text
        if options.get("include_header", True):
            final_text = add_ai_header(
                optimized_text,
                title=original_name,
                source_type=ext.replace(".", "").upper() or "DOKUMEN",
                token_count=opt_tokens,
            )

        saved_tokens = max(0, raw_tokens - opt_tokens)
        saved_pct = (saved_tokens / raw_tokens * 100) if raw_tokens > 0 else 0.0

        return {
            "status": "ok",
            "title": original_name,
            "filename": f"{sanitize_filename(original_name)}.md",
            "source_type": ext.replace(".", "").upper(),
            "markdown": final_text,
            "raw_tokens": raw_tokens,
            "opt_tokens": count_tokens(final_text),
            "saved_pct": saved_pct,
        }
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.remove(tmp_path)


def extract_youtube_id(url: str) -> str | None:
    """Mengambil ID video 11 karakter dari berbagai format link YouTube."""
    url = url.strip()
    if not url:
        return None

    parsed = urlparse(url)
    host = parsed.netloc.lower().replace("www.", "")

    video_id = None
    if host in ("youtube.com", "m.youtube.com"):
        if parsed.path == "/watch":
            video_id = parse_qs(parsed.query).get("v", [None])[0]
        elif parsed.path.startswith(("/shorts/", "/embed/", "/live/")):
            parts = parsed.path.strip("/").split("/")
            if len(parts) >= 2:
                video_id = parts[1]
    elif host == "youtu.be":
        video_id = parsed.path.strip("/").split("/")[0]

    if video_id and re.fullmatch(r"[a-zA-Z0-9_-]{11}", video_id):
        return video_id
    return None


def format_timestamp(seconds: float) -> str:
    """Mengubah detik menjadi format MM:SS atau HH:MM:SS."""
    total = int(seconds)
    hours = total // 3600
    minutes = (total % 3600) // 60
    secs = total % 60
    if hours > 0:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def _fetch_youtube_transcript(video_id: str, preferred_langs: list[str]):
    """Kompatibel dengan youtube-transcript-api versi lama (0.6.x) maupun terbaru (1.x+)."""
    if hasattr(YouTubeTranscriptApi, "list_transcripts"):
        transcript_list = YouTubeTranscriptApi.list_transcripts(video_id)
    else:
        ytt_api = YouTubeTranscriptApi()
        transcript_list = ytt_api.list(video_id)

    selected = None
    try:
        selected = transcript_list.find_transcript(preferred_langs)
    except Exception:
        # Jika bahasa pilihan tidak ada, ambil subtitle apa saja yang tersedia
        for item in transcript_list:
            selected = item
            break

    if selected is None:
        raise ValueError("Video ini tidak memiliki subtitle/transkrip yang dapat diambil.")

    fetched = selected.fetch()
    lang_code = getattr(selected, "language_code", "unknown")
    return fetched, lang_code


def convert_youtube_to_md(url: str, options: dict) -> dict:
    """Mengambil transkrip video YouTube dan memadatkannya menjadi Markdown hemat token."""
    video_id = extract_youtube_id(url)
    if not video_id:
        raise ValueError(f"Link YouTube tidak valid: {url}")

    preferred_langs = options.get("yt_langs", ["id", "en"])
    include_timestamps = options.get("yt_timestamps", False)
    remove_noise = options.get("yt_remove_noise", True)

    fetched_items, lang_code = _fetch_youtube_transcript(video_id, preferred_langs)

    # Susun versi mentah (dengan timestamp tiap baris) untuk perbandingan hemat token
    raw_lines = []
    cleaned_segments = []

    for item in fetched_items:
        text = item["text"] if isinstance(item, dict) else getattr(item, "text", "")
        start = item["start"] if isinstance(item, dict) else getattr(item, "start", 0.0)
        text = text.replace("\n", " ").strip()
        if not text:
            continue

        raw_lines.append(f"[{format_timestamp(start)}] {text}")

        if remove_noise:
            # Hapus efek suara seperti [Musik], [Tepuk tangan], (tertawa)
            text = re.sub(r"\[[^\]]+\]", "", text)
            text = re.sub(r"\([^)]*musik[^)]*\)", "", text, flags=re.IGNORECASE)
            text = re.sub(r"\s{2,}", " ", text).strip()

        if text:
            cleaned_segments.append((float(start), text))

    raw_text = "\n".join(raw_lines)

    # Gabungkan potongan kalimat menjadi paragraf padat agar sangat hemat token
    paragraphs = []
    if include_timestamps:
        # Kelompokkan per 60 detik (jauh lebih hemat daripada per 2 detik)
        current_bucket = -1
        buffer = []
        bucket_start = 0.0
        for start, seg_text in cleaned_segments:
            bucket = int(start // 60)
            if bucket != current_bucket:
                if buffer:
                    paragraphs.append(f"**[{format_timestamp(bucket_start)}]** " + " ".join(buffer))
                current_bucket = bucket
                bucket_start = start
                buffer = [seg_text]
            else:
                buffer.append(seg_text)
        if buffer:
            paragraphs.append(f"**[{format_timestamp(bucket_start)}]** " + " ".join(buffer))
    else:
        # Tanpa timestamp: gabungkan tiap ~600 karakter menjadi paragraf yang enak dibaca AI
        buffer = []
        char_len = 0
        for _, seg_text in cleaned_segments:
            buffer.append(seg_text)
            char_len += len(seg_text) + 1
            if char_len >= 600:
                paragraphs.append(" ".join(buffer))
                buffer = []
                char_len = 0
        if buffer:
            paragraphs.append(" ".join(buffer))

    body_md = f"# Transkrip YouTube ({video_id})\n\n"
    body_md += f"URL: https://www.youtube.com/watch?v={video_id} | Bahasa Subtitle: `{lang_code}`\n\n"
    body_md += "\n\n".join(paragraphs)

    optimized_text = optimize_markdown(
        body_md,
        compact_tables=True,
        remove_images=True,
        remove_extra_newlines=True,
    )

    raw_tokens = count_tokens(raw_text)
    opt_tokens = count_tokens(optimized_text)

    final_text = optimized_text
    if options.get("include_header", True):
        final_text = add_ai_header(
            optimized_text,
            title=f"YouTube_{video_id}",
            source_type=f"YOUTUBE ({lang_code})",
            token_count=opt_tokens,
        )

    saved_tokens = max(0, raw_tokens - opt_tokens)
    saved_pct = (saved_tokens / raw_tokens * 100) if raw_tokens > 0 else 0.0

    return {
        "status": "ok",
        "title": f"YouTube ({video_id})",
        "filename": f"YouTube_{video_id}.md",
        "source_type": "YOUTUBE",
        "markdown": final_text,
        "raw_tokens": raw_tokens,
        "opt_tokens": count_tokens(final_text),
        "saved_pct": saved_pct,
    }
