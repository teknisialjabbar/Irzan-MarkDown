import io
import zipfile
from datetime import datetime

import streamlit as st

from converter import convert_file_to_md, convert_youtube_to_md

# Konfigurasi halaman browser
st.set_page_config(
    page_title="IrzanMD - Konverter File & YouTube ke Markdown",
    page_icon="⚡",
    layout="wide",
)

# Simpan hasil di memori sesi agar tidak hilang saat tombol Unduh diklik
if "results" not in st.session_state:
    st.session_state["results"] = []
if "errors" not in st.session_state:
    st.session_state["errors"] = []

# --- HEADER UTAMA ---
st.title("⚡ IrzanMD")
st.caption(
    "Ubah PDF, Word, Excel, PowerPoint, dan Video YouTube menjadi Markdown (.md) "
    "yang rapi, ringan, dan hemat token untuk AI."
)

# --- SIDEBAR PENGATURAN OPTIMASI TOKEN ---
with st.sidebar:
    st.header("Pengaturan Hemat Token")

    compact_tables = st.toggle(
        "Padatkan Tabel Markdown",
        value=True,
        help="Menghapus spasi berlebih di tabel Excel/PDF. Umumnya menghemat 20-40% token pada dokumen bertabel.",
    )
    remove_images = st.toggle(
        "Hapus Gambar Base64",
        value=True,
        help="Menghapus kode gambar raksasa yang sering terbawa dari Word/PDF agar tidak membakar token.",
    )
    remove_extra_newlines = st.toggle(
        "Rapikan Baris Kosong",
        value=True,
        help="Memangkas spasi dan baris kosong berlebih.",
    )
    include_header = st.toggle(
        "Sertakan Header Metadata AI",
        value=True,
        help="Menambahkan info nama sumber & estimasi token di bagian atas file .md.",
    )

    st.divider()
    st.subheader("Pengaturan YouTube")

    yt_timestamps = st.toggle(
        "Sertakan Timestamp (Per Menit)",
        value=False,
        help="Matikan untuk penghematan token maksimal. Nyalakan jika ingin tetap tahu posisi menit pembicaraan.",
    )
    yt_remove_noise = st.toggle(
        "Hapus Noise ([Musik], dll.)",
        value=True,
        help="Menghapus label efek suara otomatis pada subtitle YouTube.",
    )
    lang_choice = st.selectbox(
        "Prioritas Bahasa Subtitle",
        options=["Indonesia lalu Inggris", "Inggris lalu Indonesia"],
    )
    yt_langs = ["id", "en"] if lang_choice.startswith("Indonesia") else ["en", "id"]

options = {
    "compact_tables": compact_tables,
    "remove_images": remove_images,
    "remove_extra_newlines": remove_extra_newlines,
    "include_header": include_header,
    "yt_timestamps": yt_timestamps,
    "yt_remove_noise": yt_remove_noise,
    "yt_langs": yt_langs,
}

# --- AREA INPUT (DOKUMEN & YOUTUBE) ---
tab_doc, tab_yt = st.tabs(["📄 Unggah Dokumen", "🎬 Link Video YouTube"])

with tab_doc:
    uploaded_files = st.file_uploader(
        "Pilih satu atau banyak file sekaligus:",
        type=["pdf", "docx", "xlsx", "xls", "pptx", "csv", "txt"],
        accept_multiple_files=True,
        help="Mendukung PDF, Word (.docx), Excel (.xlsx/.xls), PowerPoint (.pptx), CSV, dan TXT.",
    )

with tab_yt:
    yt_input = st.text_area(
        "Tempel satu atau beberapa link YouTube (pisahkan dengan baris baru / Enter):",
        height=130,
        placeholder="https://www.youtube.com/watch?v=contoh1\nhttps://youtu.be/contoh2",
    )

# --- TOMBOL KONVERSI ---
col_btn1, col_btn2 = st.columns([3, 1])
with col_btn1:
    run_btn = st.button(
        "⚡ Konversi ke Markdown Sekarang",
        type="primary",
        use_container_width=True,
    )
with col_btn2:
    clear_btn = st.button("Bersihkan Hasil", use_container_width=True)

if clear_btn:
    st.session_state["results"] = []
    st.session_state["errors"] = []
    st.rerun()

if run_btn:
    yt_links = [line.strip() for line in yt_input.splitlines() if line.strip()]
    total_tasks = len(uploaded_files) + len(yt_links)

    if total_tasks == 0:
        st.warning("Silakan unggah minimal satu dokumen atau tempel satu link YouTube terlebih dahulu.")
    else:
        new_results = []
        new_errors = []
        progress = st.progress(0, text="Memulai proses konversi...")
        done = 0

        # Proses semua file dokumen
        for f in uploaded_files:
            progress.progress(done / total_tasks, text=f"Memproses dokumen: {f.name}...")
            try:
                res = convert_file_to_md(f, options)
                new_results.append(res)
            except Exception as e:
                new_errors.append(f"Gagal memproses {f.name}: {e}")
            done += 1

        # Proses semua link YouTube
        for link in yt_links:
            progress.progress(done / total_tasks, text=f"Mengambil transkrip YouTube: {link}...")
            try:
                res = convert_youtube_to_md(link, options)
                new_results.append(res)
            except Exception as e:
                new_errors.append(f"Gagal memproses {link}: {e}")
            done += 1

        progress.progress(1.0, text="Selesai!")
        st.session_state["results"] = new_results
        st.session_state["errors"] = new_errors

# --- TAMPILKAN PESAN ERROR JIKA ADA ---
for err in st.session_state["errors"]:
    st.error(err)

# --- DASHBOARD HASIL & UNDUH ---
results = st.session_state["results"]
if results:
    st.divider()
    st.subheader("Hasil Konversi IrzanMD")

    total_raw = sum(r["raw_tokens"] for r in results)
    total_opt = sum(r["opt_tokens"] for r in results)
    total_saved = max(0, total_raw - total_opt)
    avg_saved_pct = (total_saved / total_raw * 100) if total_raw > 0 else 0.0

    m1, m2, m3 = st.columns(3)
    m1.metric("Estimasi Token Awal", f"{total_raw:,}")
    m2.metric("Token Akhir (Siap AI)", f"{total_opt:,}")
    m3.metric("Penghematan Token", f"{avg_saved_pct:.1f}%", delta=f"-{total_saved:,} token")

    # Gabungkan semua hasil menjadi 1 file Master .md
    combined_md = "\n\n---\n\n".join(r["markdown"] for r in results)
    timestamp_str = datetime.now().strftime("%Y%m%d_%H%M")

    # Buat arsip ZIP di memori jika ada lebih dari 1 hasil
    zip_buffer = io.BytesIO()
    used_names = {}
    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for r in results:
            fname = r["filename"]
            if fname in used_names:
                used_names[fname] += 1
                base = fname[:-3]
                fname = f"{base}_{used_names[fname]}.md"
            else:
                used_names[fname] = 1
            zf.writestr(fname, r["markdown"].encode("utf-8"))
    zip_buffer.seek(0)

    dl1, dl2 = st.columns(2)
    with dl1:
        st.download_button(
            label="📥 Unduh Gabungan 1 File Master (.md)",
            data=combined_md.encode("utf-8"),
            file_name=f"IrzanMD_Master_{timestamp_str}.md",
            mime="text/markdown",
            type="primary",
            use_container_width=True,
        )
    with dl2:
        st.download_button(
            label="📦 Unduh Semua File Terpisah (.zip)",
            data=zip_buffer.getvalue(),
            file_name=f"IrzanMD_Paket_{timestamp_str}.zip",
            mime="application/zip",
            use_container_width=True,
        )

    st.write("")
    st.markdown("**Pratinjau dan Salin Per Item:**")

    for idx, r in enumerate(results):
        label = (
            f"[{r['source_type']}] {r['title']} — "
            f"{r['opt_tokens']:,} token (hemat {r['saved_pct']:.1f}%)"
        )
        with st.expander(label, expanded=(len(results) == 1)):
            t_copy, t_preview = st.tabs(["Salin Teks (1 Klik)", "Pratinjau Tampilan"])
            with t_copy:
                st.caption("Klik ikon kotak kecil di pojok kanan atas area kode untuk menyalin semua teks.")
                st.code(r["markdown"], language="markdown")
            with t_preview:
                st.markdown(r["markdown"])

            st.download_button(
                label=f"Unduh {r['filename']}",
                data=r["markdown"].encode("utf-8"),
                file_name=r["filename"],
                mime="text/markdown",
                key=f"dl_item_{idx}",
            )
