package com.motionextraction.app

import android.content.ContentValues
import android.content.Context
import android.graphics.ImageFormat
import android.hardware.camera2.CameraCaptureSession
import android.hardware.camera2.CameraCharacteristics
import android.hardware.camera2.CameraDevice
import android.hardware.camera2.CameraManager
import android.hardware.camera2.CaptureRequest
import android.media.Image
import android.media.ImageReader
import android.media.MediaCodec
import android.media.MediaCodecInfo
import android.media.MediaCodecList
import android.media.MediaExtractor
import android.media.MediaFormat
import android.media.MediaMuxer
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.os.Handler
import android.os.HandlerThread
import android.provider.MediaStore
import android.util.Size
import android.view.Surface
import java.io.File
import java.nio.ByteBuffer
import java.util.concurrent.atomic.AtomicInteger
import kotlin.math.abs
import kotlin.math.ceil
import kotlin.math.max

data class RawFrame(val pixels: IntArray, val width: Int, val height: Int)

fun yuvImageToArgb(image: Image, maxEdge: Int): RawFrame? {
    if (image.planes.size < 3) return null
    val width = image.width
    val height = image.height
    val longSide = max(width, height)
    val step = max(1, (longSide + maxEdge - 1) / maxEdge)
    var outW = width / step
    var outH = height / step
    outW -= outW % 16
    outH -= outH % 16
    if (outW < 16 || outH < 16) {
        outW = width / step
        outH = height / step
        outW -= outW % 2
        outH -= outH % 2
    }
    if (outW < 2 || outH < 2) return null
    val yPlane = image.planes[0]
    val uPlane = image.planes[1]
    val vPlane = image.planes[2]
    val yBuf = yPlane.buffer
    val uBuf = uPlane.buffer
    val vBuf = vPlane.buffer
    val yPos = yBuf.position()
    val uPos = uBuf.position()
    val vPos = vBuf.position()
    val out = IntArray(outW * outH)
    for (y in 0 until outH) {
        val sy = y * step
        val yBase = yPos + sy * yPlane.rowStride
        val uBase = uPos + (sy / 2) * uPlane.rowStride
        val vBase = vPos + (sy / 2) * vPlane.rowStride
        val row = y * outW
        for (x in 0 until outW) {
            val sx = x * step
            val yy = yBuf.get(yBase + sx * yPlane.pixelStride).toInt() and 0xFF
            val uu = uBuf.get(uBase + (sx / 2) * uPlane.pixelStride).toInt() and 0xFF
            val vv = vBuf.get(vBase + (sx / 2) * vPlane.pixelStride).toInt() and 0xFF
            out[row + x] = yuvToArgb(yy, uu, vv)
        }
    }
    return RawFrame(out, outW, outH)
}

fun yuvToArgb(y: Int, u: Int, v: Int): Int {
    val c = y - 16
    val d = u - 128
    val e = v - 128
    val r = ((298 * c + 409 * e + 128) shr 8).coerceIn(0, 255)
    val g = ((298 * c - 100 * d - 208 * e + 128) shr 8).coerceIn(0, 255)
    val b = ((298 * c + 516 * d + 128) shr 8).coerceIn(0, 255)
    return (0xFF shl 24) or (r shl 16) or (g shl 8) or b
}

fun rotateArgb(frame: RawFrame, degrees: Int): RawFrame {
    val src = frame.pixels
    val width = frame.width
    val height = frame.height
    val turned = degrees % 360
    if (turned == 0) return frame
    val out = IntArray(src.size)
    when (turned) {
        90 -> {
            for (y in 0 until height) {
                for (x in 0 until width) {
                    out[x * height + (height - 1 - y)] = src[y * width + x]
                }
            }
            return evenFrame(out, height, width)
        }
        180 -> {
            for (i in src.indices) out[src.size - 1 - i] = src[i]
            return evenFrame(out, width, height)
        }
        270 -> {
            for (y in 0 until height) {
                for (x in 0 until width) {
                    out[(width - 1 - x) * height + y] = src[y * width + x]
                }
            }
            return evenFrame(out, height, width)
        }
        else -> return frame
    }
}

fun mirrorHorizontal(frame: RawFrame): RawFrame {
    val out = IntArray(frame.pixels.size)
    for (y in 0 until frame.height) {
        val row = y * frame.width
        for (x in 0 until frame.width) {
            out[row + x] = frame.pixels[row + (frame.width - 1 - x)]
        }
    }
    return RawFrame(out, frame.width, frame.height)
}

private fun evenFrame(pixels: IntArray, width: Int, height: Int): RawFrame {
    val evenW = width - width % 2
    val evenH = height - height % 2
    if (evenW == width && evenH == height) return RawFrame(pixels, width, height)
    val out = IntArray(evenW * evenH)
    for (y in 0 until evenH) {
        pixels.copyInto(out, y * evenW, y * width, y * width + evenW)
    }
    return RawFrame(out, evenW, evenH)
}

class CameraFeed(
    context: Context,
    private val onFrame: (RawFrame) -> Unit,
    private val onError: (String) -> Unit,
    private val exposureLocked: () -> Boolean = { false },
) {
    private val manager = context.getSystemService(Context.CAMERA_SERVICE) as CameraManager
    private val thread = HandlerThread("motion-camera").apply { start() }
    private val handler = Handler(thread.looper)
    private val generation = AtomicInteger(0)
    private var device: CameraDevice? = null
    private var session: CameraCaptureSession? = null
    private var reader: ImageReader? = null

    fun start() {
        val gen = generation.incrementAndGet()
        val id = chooseCamera() ?: run {
            onError("Няма камера.")
            return
        }
        val chars = manager.getCameraCharacteristics(id)
        val facing = chars.get(CameraCharacteristics.LENS_FACING)
        val sensor = chars.get(CameraCharacteristics.SENSOR_ORIENTATION) ?: 0
        val size = chooseSize(chars)
        handler.post {
            if (gen != generation.get()) return@post
            closeOnCameraThread()
            val imageReader = ImageReader.newInstance(size.width, size.height, ImageFormat.YUV_420_888, 2)
            reader = imageReader
            imageReader.setOnImageAvailableListener({ source ->
                val image = source.acquireLatestImage() ?: return@setOnImageAvailableListener
                try {
                    val raw = yuvImageToArgb(image, 640) ?: return@setOnImageAvailableListener
                    var upright = rotateArgb(raw, sensor)
                    if (facing == CameraCharacteristics.LENS_FACING_FRONT) upright = mirrorHorizontal(upright)
                    onFrame(upright)
                } catch (_: Exception) {
                } finally {
                    image.close()
                }
            }, handler)
            try {
                manager.openCamera(id, object : CameraDevice.StateCallback() {
                    override fun onOpened(camera: CameraDevice) {
                        if (gen != generation.get()) {
                            camera.close()
                            return
                        }
                        device = camera
                        try {
                            camera.createCaptureSession(
                                listOf(imageReader.surface),
                                object : CameraCaptureSession.StateCallback() {
                                    override fun onConfigured(capture: CameraCaptureSession) {
                                        if (gen != generation.get()) {
                                            capture.close()
                                            return
                                        }
                                        session = capture
                                        submitRequest()
                                    }

                                    override fun onConfigureFailed(capture: CameraCaptureSession) {
                                        onError("Камерата не тръгна.")
                                    }
                                },
                                handler,
                            )
                        } catch (_: Exception) {
                            onError("Камерата не тръгна.")
                        }
                    }

                    override fun onDisconnected(camera: CameraDevice) {
                        camera.close()
                    }

                    override fun onError(camera: CameraDevice, error: Int) {
                        camera.close()
                        onError("Камерата спря.")
                    }
                }, handler)
            } catch (_: SecurityException) {
                onError("Няма разрешение за камерата.")
            } catch (_: Exception) {
                onError("Камерата не се отваря.")
            }
        }
    }

    fun setLocked() {
        handler.post { submitRequest() }
    }

    fun stop() {
        generation.incrementAndGet()
        handler.post { closeOnCameraThread() }
    }

    private fun submitRequest() {
        val camera = device ?: return
        val capture = session ?: return
        val surface = reader?.surface ?: return
        val locked = exposureLocked()
        val request = camera.createCaptureRequest(CameraDevice.TEMPLATE_PREVIEW).apply {
            addTarget(surface)
            if (locked) {
                set(CaptureRequest.CONTROL_AE_LOCK, true)
                set(CaptureRequest.CONTROL_AWB_LOCK, true)
                set(CaptureRequest.CONTROL_AF_MODE, CaptureRequest.CONTROL_AF_MODE_OFF)
            } else {
                set(CaptureRequest.CONTROL_AE_LOCK, false)
                set(CaptureRequest.CONTROL_AWB_LOCK, false)
                set(CaptureRequest.CONTROL_AF_MODE, CaptureRequest.CONTROL_AF_MODE_CONTINUOUS_VIDEO)
            }
        }.build()
        try {
            capture.setRepeatingRequest(request, null, handler)
        } catch (_: Exception) {
        }
    }

    fun release() {
        if (!thread.isAlive) return
        stop()
        thread.quitSafely()
    }

    private fun closeOnCameraThread() {
        session?.close()
        session = null
        device?.close()
        device = null
        reader?.close()
        reader = null
    }

    private fun chooseCamera(): String? {
        val ids = manager.cameraIdList
        return ids.firstOrNull {
            manager.getCameraCharacteristics(it).get(CameraCharacteristics.LENS_FACING) ==
                CameraCharacteristics.LENS_FACING_BACK
        } ?: ids.firstOrNull()
    }

    private fun chooseSize(chars: CameraCharacteristics): Size {
        val map = chars.get(CameraCharacteristics.SCALER_STREAM_CONFIGURATION_MAP)
        val sizes = map?.getOutputSizes(ImageFormat.YUV_420_888).orEmpty()
        return sizes.minByOrNull { abs(it.width - 1280) + abs(it.height - 720) }
            ?: Size(640, 480)
    }
}

class VideoDecoder(context: Context, val uri: Uri) {
    private val extractor = MediaExtractor()
    private val pfd = context.contentResolver.openFileDescriptor(uri, "r")
    private var decoder: MediaCodec? = null
    private var inputDone = false
    var width = 0
        private set
    var height = 0
        private set
    var fps = 30f
        private set
    var durationUs = 0L
        private set
    var rotation = 0
        private set
    val frameCount: Int
        get() = if (durationUs <= 0L) 0 else (durationUs * fps / 1_000_000f).toInt().coerceAtLeast(1)

    init {
        val descriptor = pfd?.fileDescriptor ?: error("Не мога да отворя клипа.")
        extractor.setDataSource(descriptor, 0, pfd?.statSize ?: Long.MAX_VALUE)
        var track = -1
        for (i in 0 until extractor.trackCount) {
            val format = extractor.getTrackFormat(i)
            val mime = format.getString(MediaFormat.KEY_MIME).orEmpty()
            if (mime.startsWith("video/")) {
                track = i
                break
            }
        }
        if (track < 0) error("В клипа няма видео.")
        extractor.selectTrack(track)
        val format = extractor.getTrackFormat(track)
        width = format.getInteger(MediaFormat.KEY_WIDTH)
        height = format.getInteger(MediaFormat.KEY_HEIGHT)
        durationUs = if (format.containsKey(MediaFormat.KEY_DURATION)) format.getLong(MediaFormat.KEY_DURATION) else 0L
        if (format.containsKey(MediaFormat.KEY_FRAME_RATE)) {
            fps = format.getInteger(MediaFormat.KEY_FRAME_RATE).toFloat().coerceIn(1f, 480f)
        }
        val timed = fpsFromSamples()
        if (timed > 1f) fps = timed
        if (format.containsKey(MediaFormat.KEY_ROTATION)) {
            rotation = format.getInteger(MediaFormat.KEY_ROTATION)
        }
        val mime = format.getString(MediaFormat.KEY_MIME)!!
        decoder = openDecoder(mime, track)
    }

    private fun fpsFromSamples(): Float {
        var count = 0
        var first = -1L
        var last = 0L
        while (count < 200_000) {
            val time = extractor.sampleTime
            if (time < 0L) break
            if (first < 0L) first = time
            last = time
            count++
            if (!extractor.advance()) break
        }
        extractor.seekTo(0, MediaExtractor.SEEK_TO_PREVIOUS_SYNC)
        if (count < 2 || last <= first) return 0f
        return ((count - 1) * 1_000_000f / (last - first)).coerceIn(1f, 480f)
    }

    private fun openDecoder(mime: String, track: Int): MediaCodec {
        val fast = extractor.getTrackFormat(track)
        if (Build.VERSION.SDK_INT >= 23) {
            fast.setInteger(MediaFormat.KEY_OPERATING_RATE, ceil(fps).toInt())
            fast.setInteger(MediaFormat.KEY_PRIORITY, 1)
        }
        val codec = MediaCodec.createDecoderByType(mime)
        return try {
            codec.configure(fast, null, null, 0)
            codec.start()
            codec
        } catch (_: Exception) {
            codec.release()
            MediaCodec.createDecoderByType(mime).also {
                it.configure(extractor.getTrackFormat(track), null, null, 0)
                it.start()
            }
        }
    }

    /** Frames earlier than [skipBeforeUs] are decoded but not converted, which is much faster. */
    fun next(skipBeforeUs: Long = Long.MIN_VALUE): Decoded {
        val codec = decoder ?: return Decoded.End
        val info = MediaCodec.BufferInfo()
        val spins = if (inputDone) 24 else 3
        repeat(spins) {
            if (!inputDone) {
                val inIndex = codec.dequeueInputBuffer(5_000)
                if (inIndex >= 0) {
                    val buffer = codec.getInputBuffer(inIndex)
                    if (buffer != null) {
                        val size = extractor.readSampleData(buffer, 0)
                        if (size < 0) {
                            codec.queueInputBuffer(inIndex, 0, 0, 0, MediaCodec.BUFFER_FLAG_END_OF_STREAM)
                            inputDone = true
                        } else {
                            val whenUs = extractor.sampleTime.coerceAtLeast(0L)
                            codec.queueInputBuffer(inIndex, 0, size, whenUs, 0)
                            extractor.advance()
                        }
                    }
                }
            }
            val outIndex = codec.dequeueOutputBuffer(info, if (inputDone) 20_000 else 8_000)
            if (outIndex >= 0) {
                val eos = info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM != 0
                val timeUs = info.presentationTimeUs
                if (eos && info.size == 0) {
                    // Only the end mark. Reading it as a picture added a false frame after the last one.
                    codec.releaseOutputBuffer(outIndex, false)
                    return Decoded.End
                }
                if (!eos && timeUs < skipBeforeUs) {
                    codec.releaseOutputBuffer(outIndex, false)
                    return Decoded.Skipped
                }
                val image = try {
                    codec.getOutputImage(outIndex)
                } catch (_: Exception) {
                    null
                }
                val frame = if (image != null) {
                    try {
                        yuvImageToArgb(image, 640)
                    } finally {
                        image.close()
                    }
                } else {
                    null
                }
                codec.releaseOutputBuffer(outIndex, false)
                if (frame != null) return Decoded.Frame(rotateArgb(frame, rotation), timeUs)
                if (eos) return Decoded.End
            } else if (!inputDone && outIndex == MediaCodec.INFO_TRY_AGAIN_LATER) {
                return Decoded.Pending
            }
        }
        return if (inputDone) Decoded.End else Decoded.Pending
    }

    fun seekToStart() {
        val codec = decoder ?: return
        codec.flush()
        extractor.seekTo(0, MediaExtractor.SEEK_TO_PREVIOUS_SYNC)
        inputDone = false
    }

    fun seekToFraction(fraction: Float) {
        val codec = decoder ?: return
        val time = (durationUs * fraction.coerceIn(0f, 0.99f)).toLong()
        codec.flush()
        extractor.seekTo(time, MediaExtractor.SEEK_TO_PREVIOUS_SYNC)
        inputDone = false
    }

    fun close() {
        try {
            decoder?.stop()
        } catch (_: Exception) {
        }
        decoder?.release()
        decoder = null
        extractor.release()
        pfd?.close()
    }
}

sealed class Decoded {
    data class Frame(val raw: RawFrame, val timeUs: Long = 0L) : Decoded()
    data object Skipped : Decoded()
    data object Pending : Decoded()
    data object End : Decoded()
}

class Mp4Encoder(
    private val context: Context,
    private val width: Int,
    private val height: Int,
    fps: Float,
    @Volatile private var expectAudio: Boolean = false,
) {
    private var frameRate = fps.toInt().coerceIn(1, 480)
    private var lastPts = -1L
    private var encoder: MediaCodec? = null
    private var muxer: MediaMuxer? = null
    private var track = -1
    private var muxerStarted = false
    private val lock = Any()
    private var videoFormat: MediaFormat? = null
    private var audioFormat: MediaFormat? = null
    private var audioTrack = -1
    private val pending = ArrayList<Triple<Boolean, ByteArray, MediaCodec.BufferInfo>>()
    private var pendingBytes = 0L

    /** True once the file has an audio track. */
    val hasAudio: Boolean
        get() = synchronized(lock) { audioTrack >= 0 }

    fun setAudioFormat(format: MediaFormat) {
        synchronized(lock) {
            if (audioFormat == null && !muxerStarted) audioFormat = format
            tryStartMuxer()
        }
    }

    /** Audio will not come (no permission, mic error): start with video only. */
    fun dropAudio() {
        synchronized(lock) {
            expectAudio = false
            tryStartMuxer()
        }
    }

    fun writeAudio(data: ByteBuffer, info: MediaCodec.BufferInfo) {
        synchronized(lock) {
            if (muxerStarted) {
                if (audioTrack >= 0) muxer?.writeSampleData(audioTrack, data, info)
            } else {
                keepPending(false, data, info)
            }
        }
    }

    private fun keepPending(video: Boolean, data: ByteBuffer, info: MediaCodec.BufferInfo) {
        if (pendingBytes > 64L * 1024 * 1024) return
        val bytes = ByteArray(info.size)
        data.position(info.offset)
        data.get(bytes, 0, info.size)
        val copy = MediaCodec.BufferInfo().apply { set(0, info.size, info.presentationTimeUs, info.flags) }
        pending.add(Triple(video, bytes, copy))
        pendingBytes += info.size
    }

    private fun tryStartMuxer() {
        if (muxerStarted) return
        val mux = muxer ?: return
        val video = videoFormat ?: return
        if (expectAudio && audioFormat == null) return
        track = mux.addTrack(video)
        val audio = audioFormat
        if (audio != null) {
            audioTrack = try {
                mux.addTrack(audio)
            } catch (_: Exception) {
                -1
            }
        }
        mux.start()
        muxerStarted = true
        for ((isVideo, bytes, info) in pending) {
            val target = if (isVideo) track else audioTrack
            if (target >= 0) mux.writeSampleData(target, ByteBuffer.wrap(bytes), info)
        }
        pending.clear()
        pendingBytes = 0L
    }
    private var frameIndex = 0L
    private var colorFormat = MediaCodecInfo.CodecCapabilities.COLOR_FormatYUV420SemiPlanar
    private val yuv = ByteArray(width * height * 3 / 2)
    var uri: Uri? = null
        private set
    private var descriptor: android.os.ParcelFileDescriptor? = null

    fun start() {
        val values = ContentValues().apply {
            put(MediaStore.Video.Media.DISPLAY_NAME, "motion-${System.currentTimeMillis()}.mp4")
            put(MediaStore.Video.Media.MIME_TYPE, "video/mp4")
            if (Build.VERSION.SDK_INT >= 29) {
                put(MediaStore.Video.Media.RELATIVE_PATH, "Movies/Motion Extraction")
                put(MediaStore.Video.Media.IS_PENDING, 1)
            } else {
                put(MediaStore.Video.Media.DATA, legacyPath(Environment.DIRECTORY_MOVIES, "mp4"))
            }
        }
        val target = context.contentResolver.insert(MediaStore.Video.Media.EXTERNAL_CONTENT_URI, values)
            ?: error("Не мога да създам видеото.")
        uri = target
        try {
            val pfd = context.contentResolver.openFileDescriptor(target, "w") ?: error("Не мога да запиша видеото.")
            descriptor = pfd
            colorFormat = chooseColorFormat()
            encoder = startEncoder()
            muxer = MediaMuxer(pfd.fileDescriptor, MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4)
        } catch (error: Throwable) {
            stop(false) // Do not leave the empty file behind.
            throw error
        }
    }

    private fun startEncoder(): MediaCodec {
        var lastError: Exception? = null
        for (rate in listOf(frameRate, 240, 120, 60, 30).distinct()) {
            val format = MediaFormat.createVideoFormat(MediaFormat.MIMETYPE_VIDEO_AVC, width, height).apply {
                setInteger(MediaFormat.KEY_COLOR_FORMAT, colorFormat)
                val pace = (rate / 30f).coerceIn(1f, 8f)
                setInteger(MediaFormat.KEY_BIT_RATE, (width * height * 5 * pace).toInt())
                setInteger(MediaFormat.KEY_FRAME_RATE, rate)
                setInteger(MediaFormat.KEY_I_FRAME_INTERVAL, 1)
            }
            val codec = MediaCodec.createEncoderByType(MediaFormat.MIMETYPE_VIDEO_AVC)
            try {
                codec.configure(format, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE)
                codec.start()
                frameRate = rate
                return codec
            } catch (error: Exception) {
                lastError = error
                try {
                    codec.release()
                } catch (_: Exception) {
                }
            }
        }
        throw lastError ?: IllegalStateException("Енкодерът не тръгна.")
    }

    fun write(pixels: IntArray, timeUs: Long = -1L) {
        val codec = encoder ?: return
        drain(false)
        val index = codec.dequeueInputBuffer(20_000)
        if (index < 0) return
        val buffer = codec.getInputBuffer(index) ?: return
        buffer.clear()
        writeYuv(pixels, buffer)
        val period = 1_000_000L / frameRate.coerceAtLeast(1)
        val pts = if (timeUs >= 0L) {
            if (lastPts >= 0L && timeUs <= lastPts) lastPts + period else timeUs
        } else if (lastPts < 0L) {
            0L
        } else {
            lastPts + period
        }
        lastPts = pts
        frameIndex++
        codec.queueInputBuffer(index, 0, yuv.size, pts, 0)
        drain(false)
    }

    fun stop(keep: Boolean) {
        val codec = encoder
        if (codec != null) {
            try {
                val index = codec.dequeueInputBuffer(10_000)
                if (index >= 0) {
                    codec.queueInputBuffer(index, 0, 0, 0, MediaCodec.BUFFER_FLAG_END_OF_STREAM)
                }
                drain(true)
                codec.stop()
            } catch (_: Exception) {
            }
            codec.release()
        }
        encoder = null
        var written = false
        synchronized(lock) {
            expectAudio = false
            try {
                tryStartMuxer()
            } catch (_: Exception) {
            }
            try {
                if (muxerStarted) muxer?.stop()
            } catch (_: Exception) {
            }
            written = muxerStarted
            muxer?.release()
            muxer = null
        }
        descriptor?.close()
        descriptor = null
        val target = uri
        if (target != null) {
            if (keep && written) {
                if (Build.VERSION.SDK_INT >= 29) {
                    val values = ContentValues().apply { put(MediaStore.Video.Media.IS_PENDING, 0) }
                    context.contentResolver.update(target, values, null, null)
                }
            } else {
                context.contentResolver.delete(target, null, null)
                uri = null
            }
        }
    }

    private fun writeYuv(pixels: IntArray, buffer: ByteBuffer) {
        val planar = colorFormat == MediaCodecInfo.CodecCapabilities.COLOR_FormatYUV420Planar
        var yIndex = 0
        val uvStart = width * height
        var uv = uvStart
        val chroma = if (planar) width * height / 4 else 0
        for (j in 0 until height) {
            val row = j * width
            for (i in 0 until width) {
                val color = pixels[row + i]
                val r = (color shr 16) and 0xFF
                val g = (color shr 8) and 0xFF
                val b = color and 0xFF
                yuv[yIndex++] = (((66 * r + 129 * g + 25 * b + 128) shr 8) + 16).coerceIn(0, 255).toByte()
                if ((j and 1) == 0 && (i and 1) == 0) {
                    val u = (((-38 * r - 74 * g + 112 * b + 128) shr 8) + 128).coerceIn(0, 255)
                    val v = (((112 * r - 94 * g - 18 * b + 128) shr 8) + 128).coerceIn(0, 255)
                    if (planar) {
                        val sample = (j / 2) * (width / 2) + i / 2
                        yuv[uvStart + sample] = u.toByte()
                        yuv[uvStart + chroma + sample] = v.toByte()
                    } else {
                        yuv[uv++] = u.toByte()
                        yuv[uv++] = v.toByte()
                    }
                }
            }
        }
        buffer.put(yuv, 0, yuv.size)
    }

    private fun drain(end: Boolean) {
        val codec = encoder ?: return
        val info = MediaCodec.BufferInfo()
        var spins = 0
        while (spins < 40) {
            spins++
            val index = codec.dequeueOutputBuffer(info, if (end) 10_000 else 0)
            when {
                index == MediaCodec.INFO_TRY_AGAIN_LATER -> if (!end) return
                index == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED -> {
                    synchronized(lock) {
                        if (videoFormat == null) videoFormat = codec.outputFormat
                        tryStartMuxer()
                    }
                }
                index >= 0 -> {
                    val output = codec.getOutputBuffer(index)
                    if (output != null && info.size > 0 &&
                        info.flags and MediaCodec.BUFFER_FLAG_CODEC_CONFIG == 0
                    ) {
                        output.position(info.offset)
                        output.limit(info.offset + info.size)
                        synchronized(lock) {
                            if (muxerStarted) {
                                muxer?.writeSampleData(track, output, info)
                            } else if (videoFormat != null) {
                                keepPending(true, output, info)
                            }
                            Unit
                        }
                    }
                    val eos = info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM != 0
                    codec.releaseOutputBuffer(index, false)
                    if (eos) return
                }
            }
        }
    }

    private fun chooseColorFormat(): Int {
        val semi = MediaCodecInfo.CodecCapabilities.COLOR_FormatYUV420SemiPlanar
        val planar = MediaCodecInfo.CodecCapabilities.COLOR_FormatYUV420Planar
        val infos = MediaCodecList(MediaCodecList.REGULAR_CODECS).codecInfos
        val encoderInfo = infos.firstOrNull { info ->
            info.isEncoder && info.supportedTypes.any { it.equals(MediaFormat.MIMETYPE_VIDEO_AVC, true) }
        } ?: return semi
        val formats = encoderInfo.getCapabilitiesForType(MediaFormat.MIMETYPE_VIDEO_AVC).colorFormats.toSet()
        return when {
            semi in formats -> semi
            planar in formats -> planar
            else -> formats.firstOrNull() ?: semi
        }
    }
}

/** Android 8 and 9 have no RELATIVE_PATH: the full path in Movies or Pictures is given instead. */
@Suppress("DEPRECATION")
fun legacyPath(directory: String, extension: String): String {
    val folder = File(Environment.getExternalStoragePublicDirectory(directory), "Motion Extraction")
    folder.mkdirs()
    return File(folder, "motion-${System.currentTimeMillis()}.$extension").absolutePath
}
