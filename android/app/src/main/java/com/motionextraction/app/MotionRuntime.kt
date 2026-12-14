package com.motionextraction.app

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.net.Uri
import android.os.Handler
import android.os.Looper
import android.widget.Toast
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.core.content.ContextCompat
import java.util.concurrent.ConcurrentLinkedQueue
import java.util.concurrent.atomic.AtomicReference
import kotlin.math.sin
import kotlin.random.Random

class MotionRuntime(private val context: Context) {
    var bitmap by mutableStateOf<Bitmap?>(null)
        private set
    var mode by mutableStateOf("idle")
        private set
    var playing by mutableStateOf(false)
        private set
    var message by mutableStateOf("Отвори клип, пусни камерата или демото")
        private set
    var detail by mutableStateOf("")
        private set
    var span by mutableIntStateOf(30)
        private set
    var position by mutableFloatStateOf(0f)
        private set
    var recording by mutableStateOf(false)
        private set
    var exporting by mutableStateOf(false)
        private set

    @Volatile
    var settings = MotionSettings()
    @Volatile
    var effects = IirSettings()
    @Volatile
    var effectsOn = false

    private val iir = IirMotion()
    @Volatile private var iirReset = false

    fun updateEffects(next: IirSettings, reset: Boolean = false) {
        val was = effectsOn
        effects = next
        effectsOn = next.enabled
        if (reset || (next.enabled && !was)) iirReset = true
        camera?.setLocked()
    }

    fun freezeReference() {
        iir.freezeNow = true
    }

    private val mainHandler = Handler(Looper.getMainLooper())
    @Volatile private var modeValue = "idle"
    @Volatile private var playingValue = false
    @Volatile private var recordingValue = false
    @Volatile private var exportingValue = false
    @Volatile private var spanValue = 30
    @Volatile private var positionValue = 0f
    @Volatile private var detailValue = ""

    private fun onMain(block: () -> Unit) {
        mainHandler.post(block)
    }

    private fun showMessage(text: String) {
        onMain { message = text }
    }

    private val commands = ConcurrentLinkedQueue<() -> Unit>()
    private val latestCamera = AtomicReference<RawFrame?>(null)
    private val history = MotionHistory()
    private var camera: CameraFeed? = null
    private var decoder: VideoDecoder? = null
    private var encoder: Mp4Encoder? = null
    private var mic: MicRecorder? = null
    private var recordStartNs = 0L
    private var nextDue = 0L
    private var sound: ClipSound? = null
    private val clock = PlayClock()
    private var held: Decoded.Frame? = null
    private var shownUs = 0L
    private var shownNs = 0L
    // After open, play or seek: the sound and the clock start together with the first frame from syncUs on.
    private var syncing = false
    private var syncUs = 0L
    private var syncPreview = 0
    private var fps = 30f
    private var demoIndex = 0
    private var demoStatic: IntArray? = null
    private val buffers = arrayOfNulls<Bitmap>(2)
    private var front = 0
    @Volatile
    private var running = true
    private val worker = Thread(::loop, "motion-runtime").apply { start() }

    fun openVideo(uri: Uri) {
        commands.add {
            stopSource()
            try {
                val video = VideoDecoder(context, uri)
                decoder = video
                sound = ClipSound.open(context, uri)
                fps = video.fps
                updateSpan(video.fps)
                modeValue = "file"
                playingValue = true
                positionValue = 0f
                detailValue = "${video.width}×${video.height}    ${video.fps.toInt()} кадъра/сек"
                onMain {
                    mode = "file"
                    playing = true
                    position = 0f
                    message = ""
                    detail = detailValue
                }
                syncFrom(0L)
            } catch (error: Exception) {
                modeValue = "idle"
                val text = error.message ?: "Не мога да отворя този клип."
                onMain {
                    mode = "idle"
                    message = text
                }
            }
        }
    }

    fun openCamera() {
        commands.add {
            stopSource()
            modeValue = "live"
            playingValue = true
            detailValue = "Камера"
            onMain {
                mode = "live"
                playing = true
                message = ""
                detail = "Камера"
            }
            fps = 30f
            nextDue = 0L
            camera = CameraFeed(
                context,
                onFrame = { latestCamera.set(it) },
                onError = { text -> showMessage(text) },
                exposureLocked = { effects.lockExposure },
            ).also { it.start() }
        }
    }

    fun openDemo() {
        commands.add {
            stopSource()
            modeValue = "demo"
            playingValue = true
            fps = 30f
            updateSpan(30f)
            demoIndex = 0
            demoStatic = null
            detailValue = "Демо"
            onMain {
                mode = "demo"
                playing = true
                message = ""
                detail = "Демо"
            }
            nextDue = 0L
        }
    }

    fun stop() {
        commands.add {
            val saved = encoder?.uri
            stopSource()
            modeValue = "idle"
            playingValue = false
            detailValue = ""
            val text = if (saved != null) "Записът е в Movies/Motion Extraction" else "Спряно"
            onMain {
                bitmap = null
                mode = "idle"
                playing = false
                detail = ""
                message = text
            }
        }
    }

    fun togglePlay() {
        commands.add {
            if (modeValue == "file") switchPlaying(!playingValue)
        }
    }

    /**
     * The app is no longer on screen: stop the sound, and save a running recording while there is time.
     * If the app is closed during a recording, the file stays unfinished and cannot be played.
     */
    fun pause() {
        commands.add {
            if (modeValue == "file" && playingValue) switchPlaying(false)
            if (recordingValue) {
                finishRecording(true)
                onMain {
                    Toast.makeText(context, tr("Записът спря и е запазен", "Recording stopped and saved"), Toast.LENGTH_LONG)
                        .show()
                }
            }
        }
    }

    private fun switchPlaying(on: Boolean) {
        playingValue = on
        onMain { playing = on }
        syncFrom(held?.timeUs ?: if (syncing) syncUs else shownUs)
    }

    private fun syncFrom(clipUs: Long) {
        sound?.pause()
        syncing = true
        syncUs = clipUs
        syncPreview = 0
    }

    fun seek(fraction: Float) {
        commands.add {
            val video = decoder ?: return@add
            video.seekToFraction(fraction)
            history.clear()
            positionValue = fraction
            onMain { position = fraction }
            held = null
            syncFrom((video.durationUs * fraction.coerceIn(0f, 0.99f)).toLong())
        }
    }

    fun toggleRecord() {
        commands.add {
            if (recordingValue) {
                finishRecording(true)
            } else if (modeValue == "live" || modeValue == "demo") {
                recordingValue = true
                onMain {
                    recording = true
                    message = "Запис…"
                }
            }
        }
    }

    fun export() {
        commands.add { exportFile() }
    }

    fun release() {
        running = false
        commands.add { stopSource() }
        worker.join(1500)
        mainHandler.removeCallbacksAndMessages(null)
        try {
            camera?.release()
        } catch (_: Exception) {
        }
    }

    private fun loop() {
        removeUnfinishedFiles(context)
        while (true) {
            while (true) {
                val command = commands.poll() ?: break
                try {
                    command()
                } catch (error: OutOfMemoryError) {
                    showMessage("Няма достатъчно памет.")
                } catch (error: Exception) {
                    showMessage(error.message ?: "Грешка")
                }
            }
            if (!running) break
            try {
                when (modeValue) {
                    "file" -> stepFile()
                    "live" -> stepCamera()
                    "demo" -> stepDemo()
                    else -> Thread.sleep(40)
                }
            } catch (error: OutOfMemoryError) {
                showMessage("Няма достатъчно памет.")
                Thread.sleep(40)
            } catch (error: Exception) {
                showMessage(error.message ?: "Грешка")
                Thread.sleep(40)
            }
        }
    }

    private fun stepFile() {
        val video = decoder ?: return
        if (!playingValue) {
            publish(history.render(tuned()))
            Thread.sleep(40)
            return
        }
        val frame = held ?: when (val decoded = video.next(skipBefore())) {
            is Decoded.Frame -> decoded.also { held = it }
            Decoded.Skipped -> return
            Decoded.Pending -> {
                Thread.sleep(5)
                return
            }
            Decoded.End -> {
                video.seekToStart()
                history.clear()
                syncFrom(0L)
                positionValue = 0f
                onMain { position = 0f }
                return
            }
        }
        if (syncing) {
            if (frame.timeUs < syncUs && syncPreview < 2) {
                // The decoder starts at an earlier key frame. Show the motion between its first two frames,
                // so dragging the slider is not blind.
                syncPreview++
                held = null
                if (syncPreview == 2 || effectsOn) {
                    show(frame.raw)
                } else {
                    history.add(frame.raw.pixels, frame.raw.width, frame.raw.height)
                }
                return
            }
            if (syncPreview > 0) history.clear()
            syncing = false
            clock.start(frame.timeUs, System.nanoTime())
            sound?.playFrom(frame.timeUs)
        }
        val heard = sound?.positionUs ?: -1L
        if (heard >= 0L) clock.follow(heard, System.nanoTime())
        val waitMs = (frame.timeUs - clock.timeUs(System.nanoTime())) / 1000
        if (waitMs > 2) {
            Thread.sleep(waitMs.coerceAtMost(30))
            return
        }
        held = null
        shownUs = frame.timeUs
        shownNs = System.nanoTime()
        show(frame.raw)
        if (video.durationUs > 0) {
            positionValue = (frame.timeUs.toFloat() / video.durationUs).coerceIn(0f, 1f)
            val shown = positionValue
            onMain { position = shown }
        }
    }

    /** Every frame is processed while the phone keeps up. Late ones are skipped, but never all of them. */
    private fun skipBefore(): Long {
        if (syncing) return if (syncPreview >= 2) syncUs else Long.MIN_VALUE
        val now = System.nanoTime()
        if (now - shownNs > 250_000_000L) return Long.MIN_VALUE
        return clock.timeUs(now) - 60_000L
    }

    private fun stepCamera() {
        val frame = latestCamera.getAndSet(null)
        if (frame == null) {
            Thread.sleep(8)
            return
        }
        show(frame)
    }

    private fun stepDemo() {
        if (!waitForFrame()) return
        show(demoFrame())
    }

    private fun show(frame: RawFrame) {
        val rendered = if (effectsOn) {
            if (iirReset) {
                iir.reset()
                iirReset = false
            }
            iir.render(frame.pixels, frame.width, frame.height, effects, fps)
        } else {
            history.capacity = spanValue * 2 + 3
            history.add(frame.pixels, frame.width, frame.height)
            history.render(tuned())
        }
        if (recordingValue) {
            try {
                writeRecording(rendered, frame.width, frame.height)
            } catch (_: Exception) {
                // Trying again with every frame would leave a new file each time. Keep what is already saved.
                finishRecording(true)
                onMain {
                    Toast.makeText(context, tr("Записът спря заради грешка", "Recording stopped: error"), Toast.LENGTH_LONG)
                        .show()
                }
            }
        }
        val nextDetail = when (modeValue) {
            "live" -> "Камера    ${frame.width}×${frame.height}"
            "demo" -> "Демо    неподвижното изчезва"
            else -> detailValue
        }
        detailValue = nextDetail
        publish(rendered, frame.width, frame.height, nextDetail)
    }

    private fun tuned(): MotionSettings {
        val current = settings
        val spanNow = spanValue.coerceAtLeast(1)
        return current.copy(span = spanNow, delay = current.delay.coerceIn(1, spanNow))
    }

    private fun publish(
        pixels: IntArray,
        width: Int = history.width,
        height: Int = history.height,
        detailText: String? = null,
    ) {
        if (pixels.isEmpty() || width <= 1 || height <= 1) return
        val index = 1 - front
        var target = buffers[index]
        if (target == null || target.width != width || target.height != height) {
            target = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888)
            buffers[index] = target
        }
        target.setPixels(pixels, 0, width, 0, 0, width, height)
        front = index
        val shown = target
        onMain {
            bitmap = shown
            if (detailText != null) detail = detailText
        }
    }

    private fun waitForFrame(): Boolean {
        val period = (1000f / fps.coerceAtLeast(1f)).toLong()
        val now = System.currentTimeMillis()
        if (nextDue == 0L) nextDue = now
        val wait = nextDue - now
        if (wait > 2) Thread.sleep(wait)
        nextDue += period
        if (System.currentTimeMillis() - nextDue > 400) nextDue = System.currentTimeMillis()
        return true
    }

    private fun updateSpan(value: Float) {
        fps = value.coerceIn(1f, 120f)
        val next = value.toInt().coerceIn(2, 120)
        if (kotlin.math.abs(next - spanValue) >= 2) {
            spanValue = next
            onMain { span = next }
        }
    }

    private fun writeRecording(pixels: IntArray, width: Int, height: Int) {
        if (encoder == null) {
            val withMic = modeValue == "live" &&
                ContextCompat.checkSelfPermission(context, Manifest.permission.RECORD_AUDIO) ==
                PackageManager.PERMISSION_GRANTED
            recordStartNs = System.nanoTime()
            val created = Mp4Encoder(context, width, height, fps, withMic).also { it.start() }
            encoder = created
            if (withMic) mic = MicRecorder(created, recordStartNs).also { it.start() }
        }
        encoder?.write(pixels, (System.nanoTime() - recordStartNs) / 1000)
    }

    private fun finishRecording(keep: Boolean) {
        mic?.stop()
        mic = null
        encoder?.stop(keep)
        encoder = null
        recordingValue = false
        onMain { recording = false }
    }

    private fun exportFile() {
        val video = decoder ?: run {
            showMessage("Експортът е за отворен клип.")
            return
        }
        playingValue = false
        held = null
        sound?.pause()
        exportingValue = true
        onMain {
            playing = false
            exporting = true
        }
        val snapshot = tuned()
        val useEffects = effectsOn
        val effectSettings = effects
        val exportIir = if (useEffects) IirMotion() else null
        val saved = video.frameCount
        history.clear()
        System.gc()
        video.seekToStart()
        val exportHistory = MotionHistory(snapshot.span * 2 + 3)
        val audio = AudioCopier(context, video.uri)
        var recorder: Mp4Encoder? = null
        var count = 0
        var pending = 0
        try {
            val limit = if (saved > 0) saved + 90 else 200_000
            var origin = Long.MIN_VALUE
            var lastStamp = -1L
            val period = (1_000_000.0 / video.fps.coerceAtLeast(1f)).toLong().coerceAtLeast(1L)
            while (running && count < limit && pending < 400) {
                when (val decoded = video.next()) {
                    is Decoded.Frame -> {
                        pending = 0
                        if (origin == Long.MIN_VALUE) origin = decoded.timeUs
                        val current = recorder ?: run {
                            // An audio track without samples would break the saved file.
                            val end = if (video.durationUs > 0L) origin + video.durationUs else Long.MAX_VALUE
                            val audioFormat = if (audio.hasSamples(origin, end)) audio.format else null
                            Mp4Encoder(
                                context,
                                decoded.raw.width,
                                decoded.raw.height,
                                video.fps,
                                audioFormat != null,
                            ).also {
                                it.start()
                                if (audioFormat != null) it.setAudioFormat(audioFormat)
                                recorder = it
                            }
                        }
                        var stamp = (decoded.timeUs - origin).coerceAtLeast(0L)
                        if (stamp <= lastStamp) stamp = lastStamp + period
                        lastStamp = stamp
                        val pixels = if (exportIir != null) {
                            exportIir.render(
                                decoded.raw.pixels,
                                decoded.raw.width,
                                decoded.raw.height,
                                effectSettings,
                                video.fps,
                            )
                        } else {
                            exportHistory.add(decoded.raw.pixels, decoded.raw.width, decoded.raw.height)
                            exportHistory.render(snapshot)
                        }
                        // Nothing has moved yet in the first frame, and the gallery uses it as a cover.
                        // It gets the picture of the second one.
                        if (count == 1) current.write(pixels, 0L)
                        if (count > 0) current.write(pixels, stamp)
                        count++
                        if (saved > 0) positionValue = count.toFloat() / saved
                        val percent = if (saved > 0) count * 100 / saved else count
                        val shown = positionValue
                        onMain {
                            if (saved > 0) position = shown
                            message = "Експорт $percent%"
                        }
                    }
                    Decoded.End -> break
                    Decoded.Skipped -> Unit
                    Decoded.Pending -> {
                        pending++
                        Thread.sleep(5)
                    }
                }
            }
            val done = recorder
            var withSound = false
            if (done != null && origin != Long.MIN_VALUE) {
                try {
                    audio.copyTo(done, origin, origin + lastStamp + period)
                } catch (_: Exception) {
                }
                withSound = done.hasAudio
            }
            done?.stop(true)
            showMessage(if (withSound) "Готово в Movies/Motion Extraction" else "Готово в Movies/Motion Extraction  ·  без звук")
        } catch (error: OutOfMemoryError) {
            try {
                recorder?.stop(false)
            } catch (_: Throwable) {
            }
            showMessage("Няма достатъчно памет за експорта.")
        } catch (error: Exception) {
            try {
                recorder?.stop(false)
            } catch (_: Throwable) {
            }
            showMessage(error.message ?: "Грешка при запис")
        } finally {
            audio.close()
            exportingValue = false
            positionValue = 0f
            onMain {
                exporting = false
                position = 0f
            }
            video.seekToStart()
            history.clear()
            syncFrom(0L)
        }
    }

    private fun stopSource() {
        finishRecording(recordingValue)
        camera?.release()
        camera = null
        latestCamera.set(null)
        decoder?.close()
        decoder = null
        sound?.close()
        sound = null
        held = null
        history.clear()
        iir.reset()
        playingValue = false
        onMain { playing = false }
    }

    private fun demoFrame(): RawFrame {
        val width = 480
        val height = 270
        val base = demoStatic ?: IntArray(width * height).also { pixels ->
            val random = Random(1)
            for (i in pixels.indices) {
                val noise = random.nextInt(28, 46)
                pixels[i] = (0xFF shl 24) or ((noise + 6) shl 16) or (noise shl 8) or (noise + 14)
            }
            fillRect(pixels, width, 40, 30, 160, 70, 0xFF3A4038.toInt())
            fillRect(pixels, width, 300, 160, 150, 80, 0xFF4A3A30.toInt())
            demoStatic = pixels
        }
        val frame = base.copyOf()
        val index = demoIndex++
        val x = 40 + (index * 7) % (width - 80)
        val y = (110 + sin(index / 8.0) * 60).toInt()
        fillCircle(frame, width, height, x, y, 22, 0xFFF2F2EB.toInt())
        val x2 = 20 + (index * 3) % (width - 140)
        fillRect(frame, width, x2, height - 70, 90, 36, 0xFFE6AA28.toInt())
        return RawFrame(frame, width, height)
    }
}

private fun fillRect(pixels: IntArray, width: Int, x: Int, y: Int, w: Int, h: Int, color: Int) {
    for (row in y until y + h) {
        if (row < 0 || row >= pixels.size / width) continue
        for (col in x until x + w) {
            if (col in 0 until width) pixels[row * width + col] = color
        }
    }
}

private fun fillCircle(pixels: IntArray, width: Int, height: Int, cx: Int, cy: Int, radius: Int, color: Int) {
    val r2 = radius * radius
    for (y in (cy - radius)..(cy + radius)) {
        if (y !in 0 until height) continue
        for (x in (cx - radius)..(cx + radius)) {
            if (x !in 0 until width) continue
            val dx = x - cx
            val dy = y - cy
            if (dx * dx + dy * dy <= r2) pixels[y * width + x] = color
        }
    }
}
