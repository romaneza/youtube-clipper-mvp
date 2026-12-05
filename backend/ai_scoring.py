import json
import os
import re
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

try:
    from .appenv import user_settings_dir
except ImportError:  # dijalankan dari folder backend/
    from appenv import user_settings_dir
# App bundle menyimpan pengaturan di luar bundle (lihat appenv.py), supaya API key tidak pernah
# ikut ke hasil build dan tetap ada setelah app dibangun ulang.
SETTINGS_FILE = user_settings_dir() / "ai_settings.json"

GEMINI_HOST = "generativelanguage.googleapis.com"
AI_SCORE_TIMEOUT = 150       # detik; jawaban skor bisa ribuan token
AI_RERANK_TIMEOUT = 60       # juri lintas batch: jawabannya hanya urutan index
AI_MAX_OUTPUT_TOKENS = 12000  # batas atas saat model reasoning kehabisan token jawaban
AI_CORRECTION_TIMEOUT = 100
AI_CORRECTION_BATCH = 8
AI_MAX_SPLIT_DEPTH = 2

DEFAULTS = {
    "provider": "TokenHarbor",
    "base_url": "https://tokenharbor.ai/v1",
    "model": "deepseek-v4.1-flash:free",
    "enabled": True,
    "local_fallback": True,
    "api_key": "",
}


def load_settings():
    try:
        saved = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        return {**DEFAULTS, **saved}
    except (OSError, ValueError, TypeError):
        return DEFAULTS.copy()


def save_settings(data):
    """Simpan pengaturan AI.

    Normalnya API key hanya ditimpa bila ada key baru. Dua pengecualian penting:
    - `clear_api_key=True` menghapus key yang tersimpan (tombol "Hapus key"),
    - Base URL diganti tanpa key baru: key lama tidak dipakai untuk penyedia lain,
      jadi key dihapus dan pengaturan tetap tersimpan (tanpa memaksa isi key).
    """
    current = load_settings()
    old_base_url = str(current.get("base_url", "")).rstrip("/")
    current.update({
        "provider": str(data.get("provider", current["provider"])).strip() or current["provider"],
        "base_url": str(data.get("base_url", current["base_url"])).rstrip("/"),
        "model": str(data.get("model", current["model"])).strip(),
        "enabled": bool(data.get("enabled", current["enabled"])),
        "local_fallback": bool(data.get("local_fallback", current["local_fallback"])),
    })

    new_key = str(data.get("api_key") or "").strip()
    if data.get("clear_api_key"):
        current["api_key"] = ""
    elif new_key:
        current["api_key"] = new_key
    elif current["base_url"] != old_base_url:
        # Penyedia berubah: key lama tidak ikut dipindah.
        current["api_key"] = ""

    if not current["base_url"].startswith("https://"):
        raise ValueError("Base URL wajib diisi dan harus memakai HTTPS.")
    if not current["model"]:
        raise ValueError("Model ID wajib diisi.")

    SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_path = tempfile.mkstemp(
        prefix=".ai_settings_", dir=str(SETTINGS_FILE.parent)
    )
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(current, handle, indent=2)
        os.replace(temp_path, SETTINGS_FILE)
        os.chmod(SETTINGS_FILE, 0o600)
    finally:
        if os.path.exists(temp_path):
            os.unlink(temp_path)

    return public_settings(current)


def public_settings(settings=None):
    s = settings or load_settings()
    key = s.get("api_key", "")
    return {
        "provider": s["provider"],
        "base_url": s["base_url"],
        "model": s["model"],
        "enabled": s["enabled"],
        "local_fallback": s["local_fallback"],
        "api_key_configured": bool(key),
        "api_key_masked": ("••••••" + key[-4:]) if len(key) >= 4 else "",
    }


def _http_error_message(code):
    if code in (401, 403):
        return f"HTTP {code}: API key salah atau tidak punya akses."
    if code == 404:
        return "HTTP 404: model atau Base URL tidak ditemukan."
    if code == 429:
        return "HTTP 429: terlalu banyak request atau kuota habis."
    if code >= 500:
        return f"HTTP {code}: server penyedia AI bermasalah."
    return f"Penyedia AI mengembalikan HTTP {code}."


def is_gemini(base_url):
    """True jika Base URL mengarah ke Google Gemini API (endpoint kompatibel OpenAI)."""
    try:
        return (urllib.parse.urlparse(str(base_url or "")).hostname or "").lower() == GEMINI_HOST
    except ValueError:
        return False


def _http_error_detail(exc, key):
    """Pesan singkat dari badan error penyedia (key disamarkan); kosong jika tak terbaca."""
    try:
        data = json.loads(exc.read(2000).decode("utf-8", "replace"))
        if isinstance(data, list) and data:
            data = data[0]
        error = data.get("error") if isinstance(data, dict) else None
        if isinstance(error, list) and error:
            error = error[0]
        if isinstance(error, dict):
            message = error.get("message")
        elif isinstance(error, str):
            message = error
        else:
            message = data.get("message") if isinstance(data, dict) else None
        message = " ".join(str(message or "").split())
    except Exception:
        return ""
    if key:
        message = message.replace(key, "***")
    return message[:200]


def request_ai(messages, settings=None, timeout=25, max_tokens=1200, reasoning="low"):
    s = settings or load_settings()
    key = s.get("api_key", "")
    if not key:
        raise RuntimeError("API key belum disimpan.")

    url = s["base_url"].rstrip("/") + "/chat/completions"
    payload = {
        "model": s["model"],
        "messages": messages,
        "temperature": 0.1,
        "stream": False,
        "max_tokens": max_tokens,
    }
    # Model reasoning menghabiskan jatah token untuk "berpikir" sebelum menulis JSON.
    # Gemini memakai reasoning_effort "low"; penyedia OpenAI-compatible lain memakai
    # "none" agar jawaban JSON langsung ditulis. Jika tidak didukung, permintaan
    # diulang tanpa parameter itu (lihat penanganan HTTP 400 di bawah).
    if reasoning:
        payload["reasoning_effort"] = (
            reasoning if is_gemini(s["base_url"]) else "none"
        )

    result = None
    for attempt in range(2):
        request = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                result = json.loads(response.read().decode("utf-8"))
            break
        except urllib.error.HTTPError as exc:
            if exc.code in (400, 422) and "reasoning_effort" in payload and attempt == 0:
                # Model ini tidak mengenal pengaturan itu: ulangi sekali tanpa pengaturan tersebut.
                payload.pop("reasoning_effort", None)
                continue
            # Never expose the authorization header or API key.
            detail = _http_error_detail(exc, key) if exc.code in (400, 404) else ""
            raise RuntimeError(f"{_http_error_message(exc.code)} {detail}".strip()) from None
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                raise RuntimeError("Koneksi ke penyedia AI timeout.") from None
            raise RuntimeError("Tidak dapat terhubung ke penyedia AI (jaringan/URL).") from None
        except TimeoutError:
            raise RuntimeError("Koneksi ke penyedia AI timeout.") from None
        except (OSError, ValueError):
            raise RuntimeError("Tidak dapat terhubung ke penyedia AI (jaringan/URL).") from None

    try:
        choices = result.get("choices")
        if not isinstance(choices, list) or not choices:
            raise RuntimeError("Respons AI tidak memiliki choices.")

        choice = choices[0]
        message = choice.get("message") or {}
        if not isinstance(message, dict):
            raise RuntimeError("Format pesan AI tidak valid.")

        content = message.get("content")
    except (KeyError, IndexError, TypeError, AttributeError):
        raise RuntimeError("Format respons AI tidak valid.") from None

    if not isinstance(content, str) or not content.strip():
        usage = result.get("usage") or {}
        reasoning_text = message.get("reasoning_content")
        reasoning_chars = len(reasoning_text) if isinstance(reasoning_text, str) else 0
        model = str(result.get("model", "tidak tersedia"))[:100]
        finish_reason = str(choice.get("finish_reason", "tidak tersedia"))
        prompt_tokens = usage.get("prompt_tokens", "tidak tersedia")
        completion_tokens = usage.get("completion_tokens", "tidak tersedia")
        message_fields = ",".join(sorted(str(k) for k in message.keys()))

        # Model reasoning bisa menghabiskan seluruh jatah token untuk reasoning_content
        # sehingga `content` kosong. Ulangi sekali dengan jatah lebih besar.
        if finish_reason == "length" and max_tokens < AI_MAX_OUTPUT_TOKENS:
            bigger = min(AI_MAX_OUTPUT_TOKENS, max(max_tokens * 2, 4096))
            print(
                f"[ai_scoring] jawaban terpotong ({completion_tokens} token, "
                f"reasoning {reasoning_chars} karakter); ulangi dengan {bigger} token."
            )
            return request_ai(
                messages, settings=s, timeout=timeout,
                max_tokens=bigger, reasoning=reasoning,
            )

        raise RuntimeError(
            "Respons AI kosong "
            f"(model={model}; finish_reason={finish_reason}; "
            f"prompt_tokens={prompt_tokens}; "
            f"completion_tokens={completion_tokens}; "
            f"message_fields={message_fields}; "
            f"reasoning_chars={reasoning_chars})."
        )
    return content.strip()


def test_connection(data=None):
    """Always returns {ok, message, latency_ms}; never includes the key."""
    settings = load_settings()
    saved_url = settings["base_url"]
    typed_key = ""

    for name, value in (data or {}).items():
        if name == "api_key":
            typed_key = str(value or "").strip()
            if typed_key:
                settings["api_key"] = typed_key
        elif name == "provider" and value:
            settings["provider"] = str(value).strip()
        elif name == "base_url" and value:
            settings["base_url"] = str(value).strip().rstrip("/")
        elif name == "model" and value:
            settings["model"] = str(value).strip()

    if not settings["base_url"].startswith("https://"):
        return {"ok": False, "message": "Base URL harus menggunakan HTTPS.", "latency_ms": None}
    if not settings["model"]:
        return {"ok": False, "message": "Model ID tidak boleh kosong.", "latency_ms": None}
    # Do not send the saved key to a different host than the one it was saved for.
    if settings["base_url"] != saved_url and not typed_key:
        return {
            "ok": False,
            "message": "Base URL berubah. Masukkan API key lagi atau Save dulu sebelum tes.",
            "latency_ms": None,
        }

    started = time.monotonic()
    try:
        request_ai(
            [{"role": "user", "content": 'Reply with exactly {"status":"ok"}'}],
            settings=settings,
            timeout=20,
        )
    except RuntimeError as exc:
        return {"ok": False, "message": str(exc), "latency_ms": None}
    latency = int((time.monotonic() - started) * 1000)
    return {"ok": True, "message": "Respons diterima dari penyedia AI.", "latency_ms": latency}


# Penilaian AI per kelompok kandidat.
# Penilaian AI podcast: lima dimensi 0–10, total 0–50.
AI_BATCH_SIZE = 6
AI_SCORE_DIMENSIONS = (
    "hook_strength",
    "emotional_peak",
    "standalone_clarity",
    "share_trigger",
    "rewatch_value",
)


def _score_batch(chunk, min_duration=5, max_duration=90, settings=None, max_tokens=4200):
    """Nilai kandidat AI 0–50 dan keluarkan saran koreksi typo."""
    batch = []
    for candidate in chunk:
        # Teks isi klip cukup dikirim sekali (lewat transcript_segments); konteks hanya
        # segmen di luar klip. Ini memangkas prompt dan membuat jawaban AI tidak kehabisan token.
        outside = [
            seg for seg in (candidate.get("context_segments") or [])
            if not seg.get("inside_clip")
        ]
        batch.append({
            "id": candidate.get("id"),
            "start": candidate.get("start"),
            "end": candidate.get("end"),
            "transcript_segments": candidate.get("transcript_segments") or [],
            "context_segments_outside_clip": outside,
            "local_score": candidate.get("score", 0),
            "A_G": candidate.get("viral_breakdown", {}),
        })

    max_allowed = min(float(max_duration), 90.0)
    prompt = (
        "Kamu ahli strategi klip podcast pendek untuk TikTok, Reels, dan Shorts. "
        "Semua metadata keluaran wajib dalam bahasa Indonesia yang alami. Nama orang, "
        "merek, tempat, istilah teknis yang benar, dan slang yang disengaja boleh dipertahankan.\n\n"
        "TRANSKRIP: teks sudah melewati tahap koreksi sebelumnya; jangan mengoreksi atau "
        "mengubahnya lagi, dan jangan mengubah timestamp.\n\n"
        "SINYAL A–G: A pola pembuka yang mematahkan asumsi; B lonjakan emosi; C wawasan "
        "mengejutkan; D ketegangan; E alur cerita lengkap; F pengalaman yang relatable; "
        "G kalimat yang mudah dikutip. Idealnya sedikitnya dua sinyal, dan utamakan A + sinyal "
        "lain. Field nrg/nrg_peak (0–1, relatif terhadap video yang sama) adalah energi audio per "
        "segmen; angka >0,6 hanya menjadi dukungan untuk emosi jika isi ucapan juga kuat. "
        "Jangan mengaku mengukur energi audio jika nrg tidak tersedia.\n\n"
        "UJI TIGA DETIK: buka dengan inti, hindari sapaan dan pengantar kosong. suggested_start "
        "harus menangkap awal kalimat utuh dan hook yang jelas. suggested_end harus mencakup "
        "akhir pemikiran dan resolusi setelah klimaks. Ambil batas dari segmen yang disediakan "
        "(transcript_segments di dalam klip, context_segments_outside_clip sebelum/sesudah klip); "
        "pakai nilai start/end persis dari segmen. "
        "Durasi yang disarankan antara " + str(float(min_duration)) + " dan "
        + str(max_allowed) + " detik; jika tidak ada batas lebih baik, pertahankan batas awal.\n\n"
        "ANTI-NANGGUNG: penonton harus memahami konteks tanpa video asli, mendapat substansi, "
        "melihat klimaks, lalu menerima penutup yang tuntas. Jika benar-benar bergantung pada "
        "konteks luar atau terpotong sebelum payoff, standalone_clarity wajib 0. Nilai di bawah "
        "30 tetap sah. Skor 40+ hanya untuk momen luar biasa.\n\n"
        "PACING: nilai pengulangan, jeda >3 detik, bagian tidak bernilai, kepadatan informasi, "
        "dan apakah intensitas menuju puncak lalu berakhir bersih. Teks saja tidak membuktikan "
        "perubahan volume audio.\n\n"
        "SKOR VIRAL 0–50: hook_strength, emotional_peak, standalone_clarity, share_trigger, "
        "rewatch_value masing-masing 0–10. viral_score_50 adalah jumlah kelimanya.\n\n"
        "KALIBRASI SKOR (KRITIS): kandidat ini dinilai dalam kelompok kecil dan akan "
        "dibandingkan dengan kandidat dari kelompok lain yang dinilai terpisah. Nilailah "
        "kualitas absolut, bukan peringkat di dalam kelompok ini. Jangan menaikkan skor agar "
        "klip terlihat lolos; skor jujur yang rendah lebih berguna daripada skor tinggi yang "
        "palsu. Dua klip yang setara kualitasnya harus mendapat skor serupa, dari bagian video "
        "mana pun. Contoh penilaian wajar untuk klip bagus tetapi tidak luar biasa: "
        "hook_strength 9, emotional_peak 7, standalone_clarity 9, share_trigger 8, "
        "rewatch_value 6 (total 39/50), bukan 48/50.\n\n"
        "METADATA: topic berbahasa Indonesia. reason wajib berbentuk 'HOOK: ... (timestamp). "
        "PEAK: ... (timestamp). SHARE TRIGGER: ...'. hook_top_text maksimal 5 kata; "
        "hook_heading maksimal 3 kata dan huruf kapital; hook_subheading maksimal 7 kata. "
        "viral_caption maksimal 25 kata sebelum hashtag, buka dengan hook, buat rasa penasaran, "
        "ajak interaksi alami, gunakan 1–2 emoji dan sedikitnya 5 hashtag relevan. "
        "preset2_content maksimal dua baris. emoji_map berisi maksimal 6 kata/frasa khusus "
        "huruf kecil yang benar-benar muncul di transkrip akhir dan satu emoji sesuai konteks; "
        "jika tidak ada yang cocok, {}.\n\n"
        "Balas hanya array JSON. Setiap kandidat wajib berisi id, lima dimensi skor, "
        "suggested_start, suggested_end, topic, reason, viral_title, viral_caption, "
        "hook_top_text, hook_heading, hook_subheading, preset2_content, hashtags, emoji_map. "
        "Jangan menambah prosa di luar JSON.\n\n"
        + json.dumps(batch, ensure_ascii=False)
    )

    content = request_ai(
        [
            {
                "role": "system",
                "content": (
                    "Balas hanya JSON valid. Koreksi hanya kesalahan yang didukung konteks. "
                    "Pertahankan slang dan nama ambigu."
                ),
            },
            {"role": "user", "content": prompt},
        ],
        settings=settings,
        max_tokens=max_tokens,
        timeout=AI_SCORE_TIMEOUT,
    )
    parsed = _extract_json_list(content)

    by_id = {}
    for item in parsed:
        if not isinstance(item, dict) or not item.get("id"):
            continue
        try:
            metrics = {}
            for name in AI_SCORE_DIMENSIONS:
                value = float(item.get(name, 0))
                metrics[name] = round(max(0.0, min(10.0, value)), 1)
            score_50 = round(sum(metrics.values()), 1)

            raw_tags = item.get("hashtags", [])
            if isinstance(raw_tags, str):
                raw_tags = raw_tags.split()
            hashtags = []
            if isinstance(raw_tags, list):
                for raw_tag in raw_tags:
                    tag = re.sub(
                        r"[^\w]", "", str(raw_tag).strip().lstrip("#"),
                        flags=re.UNICODE,
                    )
                    if tag and ("#" + tag).lower() not in {
                        value.lower() for value in hashtags
                    }:
                        hashtags.append("#" + tag)
                    if len(hashtags) >= 5:
                        break

            for fallback_tag in (
                "#Podcast", "#PotonganPodcast", "#CeritaMenarik",
                "#WajibTahu", "#DiskusiMenarik",
            ):
                if len(hashtags) >= 5:
                    break
                if fallback_tag.lower() not in {value.lower() for value in hashtags}:
                    hashtags.append(fallback_tag)

            def text_field(key, limit=500):
                value = item.get(key, "")
                return value.strip()[:limit] if isinstance(value, str) else ""

            topic = text_field("topic", 160) or "Topik menarik"
            heading = " ".join(text_field("hook_heading", 100).split()[:3]).upper()
            title = text_field("viral_title", 160) or heading or topic
            top_text = " ".join(text_field("hook_top_text", 100).split()[:5]).upper()
            subheading = " ".join(text_field("hook_subheading", 160).split()[:7])
            preset2 = "\n".join(text_field("preset2_content", 300).splitlines()[:2])

            caption_raw = text_field("viral_caption", 1200)
            caption_body = re.sub(r"(?:\s+#\w+)+\s*$", "", caption_raw).strip()
            if not caption_body:
                caption_body = title
            caption = " ".join(caption_body.split()[:25]) + " " + " ".join(hashtags)

            reason = text_field("reason", 700)
            if not reason:
                reason = (
                    "HOOK: Pembukaan dinilai dari transkrip. "
                    "PEAK: Puncak dinilai dari isi klip. "
                    "SHARE TRIGGER: Relevan dengan pengalaman penonton."
                )

            def optional_float(source, key):
                try:
                    return float(source.get(key))
                except (TypeError, ValueError):
                    return None

            raw_emoji = item.get("emoji_map", {})
            emoji_map = {}
            if isinstance(raw_emoji, dict):
                for key, value in raw_emoji.items():
                    key, value = str(key).strip().lower(), str(value).strip()
                    if key and value:
                        emoji_map[key] = value
                    if len(emoji_map) >= 6:
                        break

            by_id[str(item["id"])] = {
                **metrics,
                "viral_score_50": score_50,
                "suggested_start": optional_float(item, "suggested_start"),
                "suggested_end": optional_float(item, "suggested_end"),
                "topic": topic,
                "reason": reason,
                "viral_title": title,
                "viral_caption": caption.strip(),
                "hook_top_text": top_text,
                "hook_heading": heading,
                "hook_subheading": subheading,
                "preset2_content": preset2,
                "hashtags": hashtags,
                "emoji_map": emoji_map,
            }
        except (TypeError, ValueError):
            continue

    if not by_id:
        raise RuntimeError("AI tidak menghasilkan skor yang dapat digunakan.")
    return by_id


def _phrase_pattern(phrase):
    left = r"(?<!\w)" if phrase and (phrase[0].isalnum() or phrase[0] == "_") else ""
    right = r"(?!\w)" if phrase and (phrase[-1].isalnum() or phrase[-1] == "_") else ""
    return left + re.escape(phrase) + right


def _replace_unique_phrase(text, original, corrected):
    if not original or not corrected:
        return text, False
    try:
        matches = list(re.finditer(_phrase_pattern(original), text, flags=re.IGNORECASE))
    except re.error:
        return text, False
    if len(matches) != 1:
        return text, False
    match = matches[0]
    return text[:match.start()] + corrected + text[match.end():], True


def apply_transcript_corrections(candidates):
    """Terapkan hanya koreksi berkeyakinan tinggi; timestamp tidak pernah diubah."""
    for candidate in candidates:
        corrections = candidate.get("corrections") or []
        text = str(candidate.get("transcript", "") or "")
        segments = candidate.get("transcript_segments")
        segments = segments if isinstance(segments, list) else []
        previously_applied = list(candidate.get("corrections_applied") or [])
        # Koreksi yang sudah diterapkan pada proses sebelumnya dilewati (idempoten).
        previous_signatures = {
            (str(value.get("original", "")).lower(),
             str(value.get("corrected", "")).lower())
            for value in previously_applied if isinstance(value, dict)
        }
        # Dalam satu proses, kesalahan yang sama boleh diperbaiki di banyak segmen;
        # yang dilewati hanya entri ganda untuk segmen yang sama.
        seen_in_pass = set()
        applied_now = []
        uncertain = list(candidate.get("uncertain_words") or [])

        for corr in corrections:
            if not isinstance(corr, dict):
                continue
            original = str(corr.get("original", "")).strip()
            corrected = str(corr.get("corrected", "")).strip()
            signature = (original.lower(), corrected.lower())
            if signature in previous_signatures:
                continue
            try:
                confidence = float(corr.get("confidence", 0))
            except (TypeError, ValueError):
                confidence = 0.0

            if not original or not corrected or confidence < 0.85:
                if original and original not in uncertain:
                    uncertain.append(original)
                continue

            selected_index = None
            try:
                c_start = float(corr["segment_start"])
                c_end = float(corr["segment_end"])
                matched = [
                    idx for idx, seg in enumerate(segments)
                    if abs(float(seg.get("start", -999)) - c_start) <= 0.08
                    and abs(float(seg.get("end", -999)) - c_end) <= 0.08
                ]
                if len(matched) == 1:
                    selected_index = matched[0]
            except (KeyError, TypeError, ValueError):
                pass

            if selected_index is None and corr.get("segment_index") is not None:
                try:
                    idx = int(corr["segment_index"])
                    if 0 <= idx < len(segments):
                        selected_index = idx
                except (TypeError, ValueError):
                    pass

            if selected_index is not None and (signature, selected_index) in seen_in_pass:
                continue

            did_apply = False
            if selected_index is not None:
                seg = segments[selected_index]
                seg["text"], did_apply = _replace_unique_phrase(
                    str(seg.get("text", "") or ""), original, corrected
                )
            elif segments:
                possible = []
                for idx, seg in enumerate(segments):
                    _, can_replace = _replace_unique_phrase(
                        str(seg.get("text", "") or ""), original, corrected
                    )
                    if can_replace:
                        possible.append(idx)
                if len(possible) == 1:
                    selected_index = possible[0]
                    seg = segments[selected_index]
                    seg["text"], did_apply = _replace_unique_phrase(
                        str(seg.get("text", "") or ""), original, corrected
                    )
            else:
                text, did_apply = _replace_unique_phrase(text, original, corrected)

            if did_apply:
                applied_now.append({
                    "original": original,
                    "corrected": corrected,
                    "reason": str(corr.get("reason", "")),
                    "confidence": confidence,
                })
                seen_in_pass.add((signature, selected_index))
            elif original and original not in uncertain:
                uncertain.append(original)

        if segments:
            text = " ".join(
                str(seg.get("text", "")).strip()
                for seg in segments if str(seg.get("text", "")).strip()
            ).strip()

        candidate["transcript"] = text
        candidate["corrected_transcript"] = text
        candidate["corrections_applied"] = previously_applied + applied_now
        candidate["uncertain_words"] = uncertain[:30]

        if text and candidate.get("title"):
            candidate["title"] = text[:90] + ("..." if len(text) > 90 else "")

        raw_emoji = candidate.get("emoji_map")
        emoji_map = {}
        if isinstance(raw_emoji, dict):
            for key, value in raw_emoji.items():
                key, value = str(key).strip().lower(), str(value).strip()
                if key and value and re.search(
                    _phrase_pattern(key), text, flags=re.IGNORECASE
                ):
                    emoji_map[key] = value
                if len(emoji_map) >= 6:
                    break
        candidate["emoji_map"] = emoji_map

    return candidates


def _extract_json_list(content):
    """Ambil array JSON dari jawaban AI; semua kegagalan menjadi RuntimeError yang seragam."""
    match = re.search(r"\[[\s\S]*\]", content or "")
    if not match:
        raise RuntimeError("AI tidak mengembalikan JSON yang valid (jawaban kosong atau terpotong).")
    try:
        parsed = json.loads(match.group(0))
    except ValueError:
        raise RuntimeError("AI tidak mengembalikan JSON yang valid (jawaban terpotong).") from None
    if not isinstance(parsed, list):
        raise RuntimeError("Format jawaban AI tidak valid.")
    return parsed


_RETRYABLE_HINTS = ("kosong", "JSON", "tidak menghasilkan skor", "timeout")


def _run_resilient(chunk, runner, depth=0):
    """Jalankan runner(chunk). Jika gagal karena jawaban kosong/terpotong/timeout,
    bagi dua kelompok dan ulangi, supaya satu jawaban besar tidak menggagalkan semuanya."""
    try:
        return runner(chunk)
    except RuntimeError as exc:
        message = str(exc)
        limit = 1 if "timeout" in message else AI_MAX_SPLIT_DEPTH
        if len(chunk) < 2 or depth >= limit or not any(h in message for h in _RETRYABLE_HINTS):
            raise
        print(f"[ai_scoring] {len(chunk)} klip gagal ({message}); dibagi dua lalu diulang.")
        middle = len(chunk) // 2
        merged, first_error = {}, None
        for part in (chunk[:middle], chunk[middle:]):
            try:
                merged.update(_run_resilient(part, runner, depth + 1))
            except RuntimeError as inner:
                first_error = first_error or inner
        if not merged and first_error:
            raise first_error
        return merged


def _parse_corrections(item):
    """Daftar koreksi + kata ragu dari satu entri jawaban AI (divalidasi)."""
    corrections = []
    raw_corrections = item.get("corrections", [])
    if isinstance(raw_corrections, list):
        for corr in raw_corrections:
            if not isinstance(corr, dict):
                continue
            original = str(corr.get("original", "")).strip()
            corrected = str(corr.get("corrected", "")).strip()
            if not original or not corrected or original == corrected:
                continue
            try:
                confidence = float(corr.get("confidence", 0))
            except (TypeError, ValueError):
                confidence = 0.0
            correction = {
                "original": original[:120],
                "corrected": corrected[:120],
                "reason": str(corr.get("reason", "")).strip()[:180],
                "confidence": max(0.0, min(1.0, confidence)),
            }
            for key in ("segment_start", "segment_end", "segment_index"):
                try:
                    correction[key] = (
                        int(corr[key]) if key == "segment_index" else float(corr[key])
                    )
                except (KeyError, TypeError, ValueError):
                    pass
            corrections.append(correction)

    uncertain = item.get("uncertain_words", [])
    if isinstance(uncertain, str):
        uncertain = [uncertain]
    if not isinstance(uncertain, list):
        uncertain = []
    uncertain = [
        str(word.get("word", "") if isinstance(word, dict) else word).strip()[:100]
        for word in uncertain
    ]
    return corrections, [word for word in uncertain if word][:30]


def _correct_batch(chunk, settings=None, max_tokens=3000):
    """Tahap 1: minta AI menandai kata yang salah ditangkap Whisper (belum diterapkan)."""
    batch = []
    for candidate in chunk:
        segments = candidate.get("transcript_segments") or []
        if not segments:
            continue
        batch.append({
            "id": candidate.get("id"),
            "segments": [
                {
                    "start": seg.get("start"),
                    "end": seg.get("end"),
                    "text": str(seg.get("text", ""))[:600],
                }
                for seg in segments
            ],
        })
    if not batch:
        return {}

    prompt = (
        "Kamu editor transkrip podcast. Temukan kata yang mungkin salah ditangkap Whisper atau "
        "salah eja, termasuk kata sifat, kata benda, istilah khusus, dan nama orang. Perbaiki "
        "hanya jika konteks mendukung dengan yakin. Jangan memformalkan slang, jangan "
        "menerjemahkan, jangan mengubah makna, jangan mengarang ucapan. Koreksi berkeyakinan "
        "tinggi harus punya confidence >= 0.85; yang masih ambigu masukkan ke uncertain_words. "
        "Setiap koreksi wajib menyertakan segment_start dan segment_end persis seperti pada "
        "segments. Jika kesalahan yang sama muncul di beberapa segmen, buat satu entri koreksi "
        "untuk setiap segmen. Jangan mengubah timestamp. Jika tidak ada yang perlu dikoreksi, "
        "beri corrections [].\n\n"
        "Balas hanya array JSON: [{\"id\": ..., \"corrections\": [{\"original\": ..., "
        "\"corrected\": ..., \"reason\": ..., \"confidence\": 0.0, \"segment_start\": ..., "
        "\"segment_end\": ...}], \"uncertain_words\": []}]. Tanpa prosa di luar JSON.\n\n"
        + json.dumps(batch, ensure_ascii=False)
    )
    content = request_ai(
        [
            {
                "role": "system",
                "content": "Balas hanya JSON valid. Koreksi hanya kesalahan yang didukung konteks.",
            },
            {"role": "user", "content": prompt},
        ],
        settings=settings,
        max_tokens=max_tokens,
        timeout=AI_CORRECTION_TIMEOUT,
    )
    by_id = {}
    for item in _extract_json_list(content):
        if isinstance(item, dict) and item.get("id"):
            corrections, uncertain = _parse_corrections(item)
            by_id[str(item["id"])] = {"corrections": corrections, "uncertain_words": uncertain}
    if not by_id:
        raise RuntimeError("AI tidak menghasilkan koreksi yang dapat digunakan (jawaban kosong).")
    return by_id


def correct_candidates(candidates):
    """Tahap 1 — Koreksi Transkrip AI. Hanya mencatat saran koreksi di tiap klip;
    penerapannya lewat apply_transcript_corrections (hanya confidence >= 0.85)."""
    settings = load_settings()
    if not settings["enabled"] or not settings.get("api_key") or not candidates:
        return candidates

    eligible = [c for c in candidates if c.get("transcript_segments")]
    by_id = {}
    for start in range(0, len(eligible), AI_CORRECTION_BATCH):
        chunk = eligible[start:start + AI_CORRECTION_BATCH]
        try:
            by_id.update(_run_resilient(chunk, lambda part: _correct_batch(part, settings=settings)))
        except Exception:
            if not by_id:
                raise
            print(
                f"[ai_scoring] koreksi kelompok {start // AI_CORRECTION_BATCH + 1} gagal; "
                "klip lain tetap memakai hasil yang tersedia."
            )

    for candidate in candidates:
        annotation = by_id.get(str(candidate.get("id")))
        if annotation:
            candidate["corrections"] = annotation["corrections"]
            candidate["uncertain_words"] = annotation["uncertain_words"]
    return candidates


_NON_TEXT_MODELS = ("embedding", "image", "tts", "audio", "live", "robotics", "aqa", "veo", "imagen")


def list_models(data=None):
    """Daftar model dari penyedia (GET {base_url}/models). Tidak pernah memuat API key."""
    settings = load_settings()
    saved_url = settings["base_url"]
    typed_key = ""
    for name, value in (data or {}).items():
        if name == "api_key":
            typed_key = str(value or "").strip()
            if typed_key:
                settings["api_key"] = typed_key
        elif name == "base_url" and value:
            settings["base_url"] = str(value).strip().rstrip("/")

    def fail(message):
        return {"ok": False, "models": [], "message": message}

    if not settings["base_url"].startswith("https://"):
        return fail("Base URL harus menggunakan HTTPS.")
    if not settings.get("api_key"):
        return fail("API key belum disimpan.")
    if settings["base_url"] != saved_url and not typed_key:
        return fail("Base URL berubah. Masukkan API key lagi atau Save dulu.")

    request = urllib.request.Request(
        settings["base_url"].rstrip("/") + "/models",
        headers={"Authorization": f"Bearer {settings['api_key']}"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            result = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return fail(_http_error_message(exc.code))
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, TimeoutError):
            return fail("Koneksi ke penyedia AI timeout.")
        return fail("Tidak dapat terhubung ke penyedia AI (jaringan/URL).")
    except TimeoutError:
        return fail("Koneksi ke penyedia AI timeout.")
    except (OSError, ValueError):
        return fail("Tidak dapat membaca daftar model dari penyedia AI.")

    items = result.get("data") if isinstance(result, dict) else None
    if items is None and isinstance(result, dict):
        items = result.get("models")
    ids = set()
    for item in items if isinstance(items, list) else []:
        raw = item.get("id") or item.get("name") if isinstance(item, dict) else item
        model_id = str(raw or "").strip()
        if model_id.startswith("models/"):
            model_id = model_id[len("models/"):]
        if model_id:
            ids.add(model_id)
    if is_gemini(settings["base_url"]):
        ids = {
            m for m in ids
            if m.startswith("gemini") and not any(word in m for word in _NON_TEXT_MODELS)
        }
    if not ids:
        return fail("Penyedia tidak mengembalikan daftar model yang bisa dipakai.")
    return {"ok": True, "models": sorted(ids)[:200], "message": f"{len(ids)} model ditemukan."}


def _rerank_summary(candidate, index):
    """Ringkasan satu kandidat untuk juri lintas batch.

    Skor lama sengaja TIDAK dikirim: angka per batch tidak terkalibrasi dan akan
    menjadi jangkar yang membuat juri mengulang peringkat yang sama.
    """
    def clip(text, limit):
        return " ".join(str(text or "").split())[:limit]

    try:
        duration = float(candidate.get("end", 0)) - float(candidate.get("start", 0))
    except (TypeError, ValueError):
        duration = 0.0

    transcript = " ".join(str(candidate.get("transcript") or "").split())
    return {
        "index": index,
        "durasi_detik": round(duration, 1),
        "topik": clip(candidate.get("topic"), 160),
        "alasan_penilaian": clip(candidate.get("ai_reason") or candidate.get("reason"), 300),
        "awal": transcript[:220],
        "akhir": transcript[-220:],
    }


def rerank_candidates(candidates, top_n=None):
    """Juri lintas batch: ranking head-to-head semua kandidat, tanpa skor mentah.

    Skor tiap batch dihasilkan panggilan terpisah yang tidak saling terkalibrasi,
    sehingga urutan berbasis `score` mentah menjadi derau (semua klip tampak 42–45/50).
    Satu panggilan murah di sini melihat seluruh kandidat sekaligus dan hanya
    mengembalikan urutan index. Kegagalan apa pun menghasilkan None, dan pemanggil
    tetap memakai urutan skor lama — tidak ada hasil yang hilang.
    """
    settings = load_settings()
    if not settings["enabled"] or not settings.get("api_key") or not candidates:
        return None

    limit = len(candidates) if top_n is None else max(2, min(int(top_n), len(candidates)))
    shortlist = candidates[:limit]
    if len(shortlist) < 2:
        return None

    summaries = [_rerank_summary(candidate, index) for index, candidate in enumerate(shortlist)]
    system_prompt = (
        "Kamu adalah juri final kurasi klip viral untuk TikTok, Reels, dan Shorts. "
        "Kandidat berasal dari segmen berbeda dalam SATU video yang sama, dinilai oleh "
        "panggilan terpisah sehingga skor lama TIDAK bisa dibandingkan — abaikan seluruh "
        "angka skor. Ranking ulang semua kandidat head-to-head berdasarkan: kekuatan hook "
        "tiga detik pertama (bobot terbesar), kelengkapan cerita (ada payoff, tidak "
        "menggantung), intensitas momen puncak, dan dorongan share. Balas HANYA array "
        "JSON berisi index kandidat, urut dari paling berpotensi viral ke paling lemah, "
        "tanpa penjelasan."
    )
    user_prompt = (
        "Peringkat semua index berikut, masing-masing tepat satu kali. "
        "Contoh format jawaban: [2,0,3,1]\n\n"
        + json.dumps(summaries, ensure_ascii=False)
    )

    try:
        content = request_ai(
            [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            settings=settings,
            timeout=AI_RERANK_TIMEOUT,
            max_tokens=600,
        )
        # Ambil array angka terakhir: model kadang menulis alasan sebelum jawabannya.
        match = None
        for found in re.finditer(r"\[[\d,\s]+\]", content or ""):
            match = found
        if not match:
            raise RuntimeError("Juri tidak mengembalikan urutan index.")
        raw_order = json.loads(match.group(0))

        order = []
        seen = set()
        for value in raw_order:
            try:
                index = int(value)
            except (TypeError, ValueError):
                continue
            if 0 <= index < len(shortlist) and index not in seen:
                seen.add(index)
                order.append(index)
        if not order:
            raise RuntimeError("Urutan juri kosong.")
        # Index yang tidak disebut juri menyusul, tetap pada urutan skor lama.
        order.extend(index for index in range(len(shortlist)) if index not in seen)
    except Exception as error:
        print(f"[ai_scoring] rerank lintas batch dilewati: {type(error).__name__}: {error}")
        return None

    for rank, index in enumerate(order):
        shortlist[index]["judge_rank"] = rank
    for candidate in candidates:
        candidate.setdefault("judge_rank", None)

    print(f"[ai_scoring] rerank lintas batch: {len(shortlist)} kandidat → urutan {order}")
    return order


def score_candidates(candidates, min_duration=5, max_duration=90):
    """Skor AI 0–50 jadi 100% skor akhir; formula lokal A–G hanya fallback.

    Kalau AI aktif dan tersedia, skor akhir = skor AI (0–100). Kalau AI tidak
    aktif, tidak ada API key, atau batch gagal, kandidat itu memakai skor lokal
    apa adanya (100% lokal).
    """
    settings = load_settings()
    if not settings["enabled"] or not settings.get("api_key") or not candidates:
        for candidate in candidates:
            candidate["scoring_mode"] = "local"
        return candidates

    by_id = {}
    for start in range(0, len(candidates), AI_BATCH_SIZE):
        chunk = candidates[start:start + AI_BATCH_SIZE]
        try:
            by_id.update(
                _run_resilient(
                    chunk,
                    lambda part: _score_batch(part, min_duration, max_duration, settings=settings),
                )
            )
        except Exception:
            if not by_id:
                raise
            print(
                f"[ai_scoring] kelompok {start // AI_BATCH_SIZE + 1} gagal; "
                "kandidat lain tetap memakai hasil yang tersedia."
            )

    for candidate in candidates:
        annotation = by_id.get(str(candidate.get("id")))
        if not annotation:
            # Batch ini gagal atau kandidat tidak dinilai AI: pakai skor lokal 100%.
            candidate["scoring_mode"] = "local"
            continue

        local_score = float(candidate.get("score", 0))
        score_50 = float(annotation["viral_score_50"])
        normalized_ai_score = score_50 * 2.0

        candidate["local_score"] = round(local_score, 1)
        candidate["ai_score_50"] = score_50
        candidate["viral_score_50"] = score_50
        candidate["ai_score"] = round(normalized_ai_score, 1)
        candidate["ai_metrics"] = {
            key: annotation[key] for key in AI_SCORE_DIMENSIONS
        }
        # Ekspos juga di level atas agar tahap seleksi bisa memakai standalone_clarity
        # (sebelumnya nilai ini hanya tersimpan di ai_metrics sehingga filter tidak pernah aktif).
        for dimension in AI_SCORE_DIMENSIONS:
            candidate[dimension] = annotation[dimension]
        candidate["ai_reason"] = annotation["reason"]

        for key in (
            "suggested_start", "suggested_end", "topic", "reason",
            "viral_title", "viral_caption", "hook_top_text", "hook_heading",
            "hook_subheading", "preset2_content", "hashtags", "emoji_map",
        ):
            candidate[key] = annotation[key]

        # Skala score tetap 0–100 agar halaman lama tetap kompatibel.
        # Penilaian 100% AI saat AI tersedia; lokal hanya fallback.
        candidate["score"] = round(normalized_ai_score, 1)
        candidate["scoring_mode"] = "ai"

    candidates.sort(key=lambda c: c.get("score", 0), reverse=True)
    return candidates


def ensure_viral_metadata(candidates):
    """Ensure every clip has usable viral metadata without changing scores."""
    stop_words = {
        "yang", "dan", "atau", "untuk", "dari", "dengan", "ini", "itu",
        "karena", "kalau", "jadi", "ada", "aku", "kamu", "dia", "kita",
        "the", "and", "for", "with", "this", "that", "you", "your",
        "what", "when", "how", "why", "from", "into", "about",
    }

    for candidate in candidates:
        transcript = str(candidate.get("transcript", "") or "").strip()
        title = str(candidate.get("title", "") or "").strip()

        if not str(candidate.get("viral_title", "") or "").strip():
            if transcript:
                sentence = re.split(r"(?<=[.!?])\s+|\n+", transcript)[0].strip()
                sentence = re.sub(r"\s+", " ", sentence)
                if len(sentence) > 100:
                    sentence = sentence[:97].rsplit(" ", 1)[0] + "..."
                candidate["viral_title"] = sentence or title or "Momen Menarik"
            elif candidate.get("type") == "visual":
                candidate["viral_title"] = "Momen Visual yang Menarik"
            else:
                candidate["viral_title"] = title or "Momen Menarik"

        existing = candidate.get("hashtags", [])
        if isinstance(existing, str):
            existing = existing.split()
        tags = []
        if isinstance(existing, list):
            for raw in existing:
                tag = re.sub(r"[^\w]", "", str(raw).lstrip("#"), flags=re.UNICODE)
                if tag and tag.lower() not in {x.lower() for x in tags}:
                    tags.append("#" + tag)
                if len(tags) >= 5:
                    break

        if not tags:
            source = " ".join((str(candidate.get("viral_title", "")), title, transcript))
            words = re.findall(r"[a-zA-Z0-9_\u00C0-\u024F]+", source.lower())
            for word in words:
                if len(word) < 4 or word in stop_words or word.isdigit():
                    continue
                tag = "#" + word
                if tag.lower() not in {x.lower() for x in tags}:
                    tags.append(tag)
                if len(tags) >= 4:
                    break

        if candidate.get("type") == "visual":
            defaults = ["#VisualStory", "#Shorts"]
        else:
            defaults = ["#Shorts", "#VideoViral"]

        for tag in defaults:
            if len(tags) >= 5:
                break
            if tag.lower() not in {x.lower() for x in tags}:
                tags.append(tag)

        candidate["hashtags"] = tags[:5]

    return candidates

