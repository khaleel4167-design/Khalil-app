package com.khalil.noor.dl

import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Environment
import android.provider.MediaStore
import androidx.core.content.ContextCompat
import com.yausername.ffmpeg.FFmpeg
import com.yausername.youtubedl_android.YoutubeDL
import com.yausername.youtubedl_android.YoutubeDLRequest
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch
import java.io.File
import java.util.UUID

data class MediaInfo(
    val url: String,
    val title: String,
    val thumb: String?,
    val uploader: String?,
    val duration: Int,
    val heights: List<Int>,
    /** الحجم التقريبي لكل جودة بالبايت (يتحسب بالخلفية بعد ما تطلع المعلومات) */
    val sizes: Map<Int, Long> = emptyMap(),
    val bestSize: Long = 0,
    val mp3Size: Long = 0,
    val m4aSize: Long = 0,
    val sized: Boolean = false,
)

sealed interface Choice {
    /** height = 0 تعني أفضل جودة متوفرة */
    data class Video(val height: Int) : Choice
    data class Audio(val mp3: Boolean) : Choice
}

sealed interface DlState {
    data object Idle : DlState
    data object Fetching : DlState
    data class Ready(val info: MediaInfo) : DlState
    data class Downloading(val info: MediaInfo, val choice: Choice, val progress: Float, val eta: Long, val line: String) : DlState
    data class Done(val info: MediaInfo, val audio: Boolean, val uri: Uri?, val name: String, val size: Long = 0) : DlState
    data class Error(val message: String, val info: MediaInfo?) : DlState
}

object Downloader {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val ready = CompletableDeferred<Boolean>()
    private val _state = MutableStateFlow<DlState>(DlState.Idle)
    val state: StateFlow<DlState> = _state

    private val _engine = MutableStateFlow("جاري التجهيز…")
    val engine: StateFlow<String> = _engine

    private var job: Job? = null
    private var jsRuntime: String? = null
    private var ytdlpVersion: String = ""

    private fun refreshVersion(app: Context) {
        ytdlpVersion = runCatching { YoutubeDL.getInstance().version(app) }.getOrNull() ?: ""
        _engine.value = "الإصدار " + ytdlpVersion.ifBlank { "؟" }
    }

    /** يوتيوب صار يحتاج محرك جافاسكربت لفك الحماية؛ ندمج QuickJS داخل التطبيق */
    private fun YoutubeDLRequest.common(): YoutubeDLRequest {
        addOption("--no-playlist")
        val js = jsRuntime
        // الخيار موجود في yt-dlp من نوفمبر 2025 وطالع
        if (js != null && ytdlpVersion.take(7) >= "2025.11") addOption("--js-runtimes", "quickjs:$js")
        return this
    }
    private var processId: String? = null

    fun init(c: Context) {
        val app = c.applicationContext
        scope.launch {
            try {
                YoutubeDL.getInstance().init(app)
                FFmpeg.getInstance().init(app)
                jsRuntime = File(app.applicationInfo.nativeLibraryDir, "libqjs.so").takeIf { it.exists() }?.absolutePath
                val p = app.getSharedPreferences("dl", Context.MODE_PRIVATE)
                val last = p.getLong("lastUpdate", 0L)
                val doUpdate = {
                    runCatching { YoutubeDL.getInstance().updateYoutubeDL(app, YoutubeDL.UpdateChannel.STABLE) }
                        .onSuccess { p.edit().putLong("lastUpdate", System.currentTimeMillis()).apply() }
                }
                if (last == 0L) {
                    // أول تشغيل: نحدّث المحرك قبل أول تحميل لأن النسخة المدمجة قديمة
                    _engine.value = "يحدّث محرك التحميل لأول مرة…"
                    doUpdate()
                }
                refreshVersion(app)
                ready.complete(true)
                // بعدها تحديث تلقائي كل 3 أيام
                if (last != 0L && System.currentTimeMillis() - last > 3L * 24 * 3600 * 1000) {
                    doUpdate()
                    refreshVersion(app)
                }
            } catch (e: Throwable) {
                ready.complete(false)
                _engine.value = "تعذّر تجهيز محرك التحميل"
            }
        }
    }

    fun reset() {
        if (_state.value !is DlState.Downloading) _state.value = DlState.Idle
    }

    fun fetch(rawUrl: String) {
        val url = extractUrl(rawUrl) ?: run {
            _state.value = DlState.Error("ما لقيت رابط صحيح. انسخي رابط الفيديو من يوتيوب أو تيك توك.", null)
            return
        }
        job?.cancel()
        _state.value = DlState.Fetching
        job = scope.launch {
            // الطريقة السريعة: معلومات الفيديو من يوتيوب/تيك توك مباشرة (ثانية وحدة)
            // بدل تشغيل محرك التحميل مرتين. المحرك يشتغل مرة وحدة وقت التحميل.
            quickInfo(url)?.let {
                _state.value = DlState.Ready(it)
                // الأحجام والجودات المتوفرة فعلاً نحسبها بالخلفية
                sizeJob?.cancel()
                sizeJob = scope.launch {
                    if (!ready.await()) return@launch
                    runCatching { withSizes(it, YoutubeDL.getInstance().getInfo(YoutubeDLRequest(url).common())) }
                        .onSuccess { full ->
                            val st = _state.value
                            if (st is DlState.Ready && st.info.url == it.url) _state.value = DlState.Ready(full)
                        }
                }
                return@launch
            }
            if (!ready.await()) {
                _state.value = DlState.Error("محرك التحميل ما اشتغل. سكّري التطبيق وافتحيه من جديد.", null)
                return@launch
            }
            try {
                val req = YoutubeDLRequest(url).common()
                val v = YoutubeDL.getInstance().getInfo(req)
                val base = MediaInfo(
                    url = url,
                    title = v.title ?: "بدون عنوان",
                    thumb = v.thumbnail,
                    uploader = v.uploader,
                    duration = v.duration,
                    heights = emptyList(),
                )
                _state.value = DlState.Ready(withSizes(base, v))
            } catch (e: Throwable) {
                _state.value = DlState.Error(friendly(e), null)
            }
        }
    }

    private var sizeJob: Job? = null

    /** يحسب حجم كل جودة بنفس طريقة اختيار الصيغة وقت التحميل */
    private fun withSizes(info: MediaInfo, v: com.yausername.youtubedl_android.mapper.VideoInfo): MediaInfo {
        val dur = v.duration.toDouble()
        val fmts = v.formats ?: arrayListOf()
        fun size(f: com.yausername.youtubedl_android.mapper.VideoFormat?): Long {
            if (f == null) return 0
            if (f.fileSize > 0) return f.fileSize
            if (f.fileSizeApproximate > 0) return f.fileSizeApproximate
            return if (f.tbr > 0 && dur > 0) (f.tbr * 125.0 * dur).toLong() else 0
        }
        fun isVideo(f: com.yausername.youtubedl_android.mapper.VideoFormat) = (f.vcodec ?: "none") != "none"
        fun isAudio(f: com.yausername.youtubedl_android.mapper.VideoFormat) = (f.acodec ?: "none") != "none"
        val vids = fmts.filter { isVideo(it) && !isAudio(it) && it.height > 0 }
        val muxed = fmts.filter { isVideo(it) && isAudio(it) }
        val auds = fmts.filter { !isVideo(it) && isAudio(it) }
        val bestA = (auds.filter { it.ext == "m4a" }.ifEmpty { auds }).maxByOrNull { it.abr * 1_000_000L + size(it) / 1000 }
        val aSize = size(bestA)
        fun pick(c: List<com.yausername.youtubedl_android.mapper.VideoFormat>) =
            c.maxWithOrNull(compareBy({ it.height }, { it.tbr }))
        val heights = fmts.filter { isVideo(it) && it.height > 0 }.map { normalizeHeight(it.height) }
            .distinct().sortedDescending()
        val sizes = heights.associateWith { h ->
            val c = if (h > 1080) {
                pick(vids.filter { it.height in 1081..h && (it.vcodec ?: "").startsWith("vp09") })
                    ?: pick(vids.filter { it.height in 1081..h })
                    ?: pick(vids.filter { it.height <= h && (it.vcodec ?: "").startsWith("avc") })
                    ?: pick(vids.filter { it.height <= h })
            } else {
                pick(vids.filter { it.height <= h && (it.vcodec ?: "").startsWith("avc") })
                    ?: pick(vids.filter { it.height <= h })
            }
            if (c != null) size(c).let { if (it > 0) it + aSize else 0 }
            else size(pick(muxed.filter { it.height <= h }))
        }
        val best = if (vids.isEmpty()) size(pick(muxed)) else size(pick(vids)).let { if (it > 0) it + aSize else 0 }
        return info.copy(
            heights = heights.ifEmpty { info.heights },
            duration = if (info.duration > 0) info.duration else v.duration,
            sizes = sizes, bestSize = best, m4aSize = aSize,
            mp3Size = if (dur > 0) (dur * 245 * 125).toLong() else 0,
            sized = true,
        )
    }

    fun download(c: Context, info: MediaInfo, choice: Choice) {
        val app = c.applicationContext
        job?.cancel()
        val id = UUID.randomUUID().toString()
        processId = id
        _state.value = DlState.Downloading(info, choice, 0f, 0, "يبدأ التحميل…")
        ContextCompat.startForegroundService(app, Intent(app, DownloadService::class.java))

        job = scope.launch {
            if (!ready.isCompleted) _state.value = DlState.Downloading(info, choice, 0f, 0, "يجهّز محرك التحميل…")
            if (!ready.await()) {
                _state.value = DlState.Error("محرك التحميل ما اشتغل. سكّري التطبيق وافتحيه من جديد.", info)
                return@launch
            }
            val dir = File(app.getExternalFilesDir(null) ?: app.filesDir, "dl/$id").apply { mkdirs() }
            try {
                val req = YoutubeDLRequest(info.url).common()
                req.addOption("--no-mtime")
                req.addOption("-N", "4")
                req.addOption("-o", dir.absolutePath + "/%(title).80B.%(ext)s")
                when (choice) {
                    is Choice.Video -> {
                        val h = choice.height
                        val f = when {
                            // 2K و 4K: يوتيوب ما يوفّرها إلا بصيغة VP9/AV1، فنفضّل VP9 لأنه يشتغل على أغلب الجوالات
                            h > 1080 -> "bv*[height<=$h][height>1080][vcodec^=vp09]+ba[ext=m4a]/" +
                                "bv*[height<=$h][height>1080][vcodec^=vp09]+ba/" +
                                "bv*[height<=$h][height>1080]+ba[ext=m4a]/bv*[height<=$h][height>1080]+ba/" +
                                "bv*[height<=$h][vcodec^=avc]+ba[ext=m4a]/bv*[height<=$h]+ba/b[height<=$h]/bv*+ba/b"
                            // لين 1080: H.264 أفضل توافق مع الاستوديو والواتساب
                            h > 0 -> "bv*[height<=$h][vcodec^=avc]+ba[ext=m4a]/bv*[height<=$h]+ba/b[height<=$h]/bv*+ba/b"
                            // أفضل جودة متوفرة (تيك توك وغيره)
                            else -> "bv*+ba[ext=m4a]/bv*+ba/b"
                        }
                        req.addOption("-f", f)
                        req.addOption("--merge-output-format", "mp4")
                    }
                    is Choice.Audio -> {
                        req.addOption("-f", if (choice.mp3) "ba/b" else "ba[ext=m4a]/ba/b")
                        req.addOption("-x")
                        req.addOption("--audio-format", if (choice.mp3) "mp3" else "m4a")
                        req.addOption("--audio-quality", "0")
                    }
                }

                YoutubeDL.getInstance().execute(req, id) { progress, eta, line ->
                    _state.value = DlState.Downloading(info, choice, progress.coerceIn(0f, 100f), eta, line)
                }

                val file = dir.listFiles()
                    ?.filter { it.isFile && !it.name.endsWith(".part") && !it.name.endsWith(".ytdl") }
                    ?.maxByOrNull { it.length() }
                    ?: throw IllegalStateException("ما انحفظ أي ملف")

                _state.value = DlState.Downloading(info, choice, 100f, 0, "يحفظ في الجوال…")
                val audio = choice is Choice.Audio
                val bytes = file.length()
                val uri = saveToGallery(app, file, audio)
                _state.value = DlState.Done(info, audio, uri, file.name, bytes)
            } catch (e: YoutubeDL.CanceledException) {
                _state.value = DlState.Ready(info)
            } catch (e: Throwable) {
                if (_state.value is DlState.Downloading) _state.value = DlState.Error(friendly(e), info)
            } finally {
                dir.deleteRecursively()
                processId = null
            }
        }
    }

    fun cancel() {
        val st = _state.value
        processId?.let { runCatching { YoutubeDL.getInstance().destroyProcessById(it) } }
        job?.cancel()
        if (st is DlState.Downloading) _state.value = DlState.Ready(st.info)
    }

    /** تحديث محرك التحميل يدوياً */
    fun updateEngine(c: Context) {
        val app = c.applicationContext
        scope.launch {
            _engine.value = "جاري التحديث…"
            if (!ready.await()) { _engine.value = "تعذّر تجهيز محرك التحميل"; return@launch }
            try {
                val st = YoutubeDL.getInstance().updateYoutubeDL(app, YoutubeDL.UpdateChannel.STABLE)
                app.getSharedPreferences("dl", Context.MODE_PRIVATE).edit()
                    .putLong("lastUpdate", System.currentTimeMillis()).apply()
                refreshVersion(app)
                val v = ytdlpVersion.ifBlank { "؟" }
                _engine.value = if (st == YoutubeDL.UpdateStatus.ALREADY_UP_TO_DATE)
                    "محدّث (الإصدار $v)" else "تم التحديث (الإصدار $v)"
            } catch (e: Throwable) {
                _engine.value = "فشل التحديث، تأكدي من الإنترنت"
            }
        }
    }

    // ------------------------------------------------------------------

    private fun normalizeHeight(h: Int): Int = when {
        h >= 2000 -> 2160
        h >= 1400 -> 1440
        h >= 1000 -> 1080
        h >= 700 -> 720
        h >= 470 -> 480
        h >= 350 -> 360
        h >= 230 -> 240
        else -> 144
    }

    private val YT_ID = Regex("""(?:youtube\.com/(?:watch\?(?:.*&)?v=|shorts/|live/|embed/)|youtu\.be/)([A-Za-z0-9_-]{11})""")

    /** معلومات سريعة عن طريق oEmbed: العنوان والصورة والقناة بدون تشغيل yt-dlp */
    private fun quickInfo(url: String): MediaInfo? {
        val yt = YT_ID.find(url)?.groupValues?.get(1)
        val tiktok = url.contains("tiktok.com", true)
        val endpoint = when {
            yt != null -> "https://www.youtube.com/oembed?format=json&url=" +
                java.net.URLEncoder.encode("https://www.youtube.com/watch?v=$yt", "UTF-8")
            tiktok -> "https://www.tiktok.com/oembed?url=" + java.net.URLEncoder.encode(url, "UTF-8")
            else -> return null
        }
        return try {
            val con = (java.net.URL(endpoint).openConnection() as java.net.HttpURLConnection).apply {
                connectTimeout = 6000; readTimeout = 6000
                setRequestProperty("User-Agent", "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/124 Mobile Safari/537.36")
            }
            if (con.responseCode != 200) return null
            val j = org.json.JSONObject(con.inputStream.bufferedReader().use { it.readText() })
            MediaInfo(
                // للتحميل نستخدم الرابط الأصلي (يشمل الشورتس وروابط تيك توك المختصرة)
                url = if (yt != null) "https://www.youtube.com/watch?v=$yt" else url,
                title = j.optString("title").ifBlank { "بدون عنوان" },
                thumb = if (yt != null) "https://i.ytimg.com/vi/$yt/hqdefault.jpg"
                else j.optString("thumbnail_url").ifBlank { null },
                uploader = j.optString("author_name").ifBlank { null },
                duration = 0,
                // يوتيوب: نعرض الجودات المعتادة، والمحرك ينزل لأقرب جودة متوفرة
                heights = if (yt != null) listOf(2160, 1440, 1080, 720, 480, 360) else emptyList(),
            )
        } catch (e: Throwable) {
            null
        }
    }

    /** "[download]  45.3% of ~ 123.45MiB at ..." → عدد البايتات الكلي */
    fun totalFromLine(line: String): Long {
        val m = Regex("""of\s+~?\s*([\d.]+)\s*([KMG])iB""").find(line) ?: return 0
        val n = m.groupValues[1].toDoubleOrNull() ?: return 0
        val mult = when (m.groupValues[2]) { "K" -> 1024.0; "M" -> 1048576.0; else -> 1073741824.0 }
        return (n * mult).toLong()
    }

    fun extractUrl(text: String): String? =
        Regex("""https?://\S+""").find(text)?.value?.trimEnd('.', ',', ')', '"', '\'')

    private fun friendly(e: Throwable): String {
        val m = (e.message ?: e.toString())
        return when {
            m.contains("Connection reset", true) || m.contains("handshake", true) || m.contains("SSL", false) ->
                "الاتصال بيوتيوب انقطع. لو كنتي في بلد يحجب يوتيوب شغّلي VPN وجربي مرة ثانية."
            m.contains("Sign in to confirm", true) || m.contains("bot", true) ->
                "يوتيوب طلب تأكيد. اضغطي \"تحديث محرك التحميل\" تحت وجربي مرة ثانية."
            m.contains("Unable to resolve host", true) || m.contains("network", true) ||
                m.contains("timed out", true) -> "تأكدي من اتصال الإنترنت وجربي مرة ثانية."
            m.contains("Private video", true) -> "هذا الفيديو خاص وما ينفع يتحمّل."
            m.contains("Unsupported URL", true) -> "هذا الرابط غير مدعوم."
            m.contains("is not available", true) || m.contains("unavailable", true) ->
                "الفيديو غير متوفر."
            else -> {
                val line = m.lines().firstOrNull { it.contains("ERROR", true) } ?: m.lines().firstOrNull() ?: m
                "صار خطأ: " + line.take(160)
            }
        }
    }

    private fun mime(name: String, audio: Boolean): String = when (name.substringAfterLast('.').lowercase()) {
        "mp4" -> if (audio) "audio/mp4" else "video/mp4"
        "m4a" -> "audio/mp4"
        "mp3" -> "audio/mpeg"
        "webm" -> if (audio) "audio/webm" else "video/webm"
        "mkv" -> "video/x-matroska"
        "opus", "ogg" -> "audio/ogg"
        else -> if (audio) "audio/*" else "video/*"
    }

    private fun saveToGallery(c: Context, f: File, audio: Boolean): Uri? {
        val cr = c.contentResolver
        val collection = if (audio)
            MediaStore.Audio.Media.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY)
        else MediaStore.Video.Media.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY)
        val values = ContentValues().apply {
            put(MediaStore.MediaColumns.DISPLAY_NAME, f.name)
            put(MediaStore.MediaColumns.MIME_TYPE, mime(f.name, audio))
            put(MediaStore.MediaColumns.RELATIVE_PATH,
                (if (audio) Environment.DIRECTORY_MUSIC else Environment.DIRECTORY_MOVIES) + "/Eman")
            put(MediaStore.MediaColumns.IS_PENDING, 1)
        }
        val uri = cr.insert(collection, values) ?: return null
        cr.openOutputStream(uri)?.use { out -> f.inputStream().use { it.copyTo(out) } }
        values.clear()
        values.put(MediaStore.MediaColumns.IS_PENDING, 0)
        cr.update(uri, values, null, null)
        return uri
    }
}
