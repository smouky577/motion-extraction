package com.motionextraction.app

import android.annotation.SuppressLint
import android.content.Context
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaCodec
import android.media.MediaCodecInfo
import android.media.MediaExtractor
import android.media.MediaFormat
import android.media.MediaRecorder
import android.net.Uri
import java.nio.ByteBuffer

/** Copies the audio track of a clip into an export without re-encoding. */
class AudioCopier(context: Context, uri: Uri) {
    private val extractor = MediaExtractor()
    private val pfd = context.contentResolver.openFileDescriptor(uri, "r")
    var format: MediaFormat? = null
        private set

    init {
        try {
            val descriptor = pfd?.fileDescriptor
            if (descriptor != null) {
                extractor.setDataSource(descriptor, 0, pfd?.statSize ?: Long.MAX_VALUE)
                for (i in 0 until extractor.trackCount) {
                    val candidate = extractor.getTrackFormat(i)
                    if (candidate.getString(MediaFormat.KEY_MIME).orEmpty().startsWith("audio/")) {
                        extractor.selectTrack(i)
                        format = candidate
                        break
                    }
                }
            }
        } catch (_: Exception) {
            format = null
        }
    }

    /** False when the clip has an audio track with nothing in it for this part of the video. */
    fun hasSamples(originUs: Long, endUs: Long): Boolean {
        if (format == null) return false
        extractor.seekTo(originUs.coerceAtLeast(0L), MediaExtractor.SEEK_TO_PREVIOUS_SYNC)
        while (true) {
            val time = extractor.sampleTime
            if (time < 0L || time > endUs) return false
            if (time >= originUs) return true
            if (!extractor.advance()) return false
        }
    }

    /** Writes audio samples from [originUs] to [endUs] (clip time), shifted to start at 0. */
    fun copyTo(target: Mp4Encoder, originUs: Long, endUs: Long) {
        val source = format ?: return
        if (!target.hasAudio) return
        val size = if (source.containsKey(MediaFormat.KEY_MAX_INPUT_SIZE)) {
            source.getInteger(MediaFormat.KEY_MAX_INPUT_SIZE).coerceAtLeast(64 * 1024)
        } else {
            256 * 1024
        }
        val buffer = ByteBuffer.allocateDirect(size)
        val info = MediaCodec.BufferInfo()
        extractor.seekTo(originUs.coerceAtLeast(0L), MediaExtractor.SEEK_TO_PREVIOUS_SYNC)
        var last = -1L
        while (true) {
            buffer.clear()
            val read = extractor.readSampleData(buffer, 0)
            if (read < 0) break
            val time = extractor.sampleTime
            if (time > endUs) break
            val stamp = time - originUs
            if (stamp >= 0L && stamp > last) {
                val flags = if (extractor.sampleFlags and MediaExtractor.SAMPLE_FLAG_SYNC != 0) {
                    MediaCodec.BUFFER_FLAG_KEY_FRAME
                } else {
                    0
                }
                info.set(0, read, stamp, flags)
                buffer.position(0)
                buffer.limit(read)
                target.writeAudio(buffer, info)
                last = stamp
            }
            if (!extractor.advance()) break
        }
    }

    fun close() {
        try {
            extractor.release()
        } catch (_: Exception) {
        }
        try {
            pfd?.close()
        } catch (_: Exception) {
        }
    }
}

/** Records the microphone to AAC (mono, 44.1 kHz) into [target], timed from [startNs] (System.nanoTime). */
class MicRecorder(private val target: Mp4Encoder, private val startNs: Long) {
    @Volatile private var running = false
    private var thread: Thread? = null

    fun start() {
        running = true
        thread = Thread(::run, "motion-mic").apply { start() }
    }

    fun stop() {
        running = false
        thread?.join(2000)
        thread = null
    }

    @SuppressLint("MissingPermission")
    private fun run() {
        val rate = 44_100
        var record: AudioRecord? = null
        var codec: MediaCodec? = null
        try {
            val minBuffer = AudioRecord.getMinBufferSize(rate, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
            if (minBuffer <= 0) error("mic")
            record = AudioRecord(
                MediaRecorder.AudioSource.CAMCORDER,
                rate,
                AudioFormat.CHANNEL_IN_MONO,
                AudioFormat.ENCODING_PCM_16BIT,
                maxOf(minBuffer * 2, 8192),
            )
            if (record.state != AudioRecord.STATE_INITIALIZED) error("mic")
            val format = MediaFormat.createAudioFormat(MediaFormat.MIMETYPE_AUDIO_AAC, rate, 1).apply {
                setInteger(MediaFormat.KEY_AAC_PROFILE, MediaCodecInfo.CodecProfileLevel.AACObjectLC)
                setInteger(MediaFormat.KEY_BIT_RATE, 128_000)
                setInteger(MediaFormat.KEY_MAX_INPUT_SIZE, 16 * 1024)
            }
            codec = MediaCodec.createEncoderByType(MediaFormat.MIMETYPE_AUDIO_AAC)
            codec.configure(format, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE)
            codec.start()
            record.startRecording()
            val chunk = ByteArray(4096)
            var samples = 0L
            var firstUs = -1L
            val info = MediaCodec.BufferInfo()
            var ended = false
            var eosSent = false
            var tail = 0
            while (!ended) {
                val stopping = !running
                if (eosSent && ++tail > 300) break
                val inIndex = if (eosSent) -1 else codec.dequeueInputBuffer(10_000)
                if (inIndex >= 0) {
                    val input = codec.getInputBuffer(inIndex)!!
                    input.clear()
                    if (stopping) {
                        codec.queueInputBuffer(inIndex, 0, 0, ptsOf(firstUs, samples, rate), MediaCodec.BUFFER_FLAG_END_OF_STREAM)
                        eosSent = true
                    } else {
                        val read = record.read(chunk, 0, minOf(chunk.size, input.remaining()))
                        if (read > 0) {
                            if (firstUs < 0L) {
                                val nowUs = (System.nanoTime() - startNs) / 1000
                                firstUs = (nowUs - read / 2 * 1_000_000L / rate).coerceAtLeast(0L)
                            }
                            input.put(chunk, 0, read)
                            codec.queueInputBuffer(inIndex, 0, read, ptsOf(firstUs, samples, rate), 0)
                            samples += read / 2
                        } else {
                            codec.queueInputBuffer(inIndex, 0, 0, ptsOf(firstUs, samples, rate), 0)
                        }
                    }
                }
                while (true) {
                    val outIndex = codec.dequeueOutputBuffer(info, if (stopping) 10_000 else 0)
                    if (outIndex == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) {
                        target.setAudioFormat(codec.outputFormat)
                    } else if (outIndex >= 0) {
                        val output = codec.getOutputBuffer(outIndex)
                        if (output != null && info.size > 0 &&
                            info.flags and MediaCodec.BUFFER_FLAG_CODEC_CONFIG == 0
                        ) {
                            output.position(info.offset)
                            output.limit(info.offset + info.size)
                            target.writeAudio(output, info)
                        }
                        val eos = info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM != 0
                        codec.releaseOutputBuffer(outIndex, false)
                        if (eos) {
                            ended = true
                            break
                        }
                    } else {
                        break
                    }
                }
            }
        } catch (_: Throwable) {
            target.dropAudio()
        } finally {
            try {
                record?.stop()
            } catch (_: Exception) {
            }
            record?.release()
            try {
                codec?.stop()
            } catch (_: Exception) {
            }
            codec?.release()
        }
    }

    private fun ptsOf(firstUs: Long, samples: Long, rate: Int): Long =
        firstUs.coerceAtLeast(0L) + samples * 1_000_000L / rate
}
