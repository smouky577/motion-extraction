package com.motionextraction.app

import android.content.Context
import android.media.AudioAttributes
import android.media.MediaPlayer
import android.net.Uri
import kotlin.math.abs

/** Plays only the sound of a clip. The picture is drawn by MotionRuntime. */
class ClipSound private constructor(private val player: MediaPlayer) {
    private var jumpUs = -1L
    private var jumpNs = 0L

    /** Where the sound is now in clip time, or -1 when it is not playing. */
    val positionUs: Long
        get() = try {
            if (player.isPlaying) afterJump(player.currentPosition * 1000L) else -1L
        } catch (_: Exception) {
            -1L
        }

    /** For a moment after a jump the player still reports the old place. Until then the new one is used. */
    private fun afterJump(reportedUs: Long): Long {
        if (jumpUs < 0L) return reportedUs
        val arrived = reportedUs in (jumpUs - 100_000L)..(jumpUs + 1_500_000L)
        if (arrived || System.nanoTime() - jumpNs > 1_500_000_000L) {
            jumpUs = -1L
            return reportedUs
        }
        return jumpUs
    }

    fun playFrom(clipUs: Long) {
        try {
            val ms = (clipUs / 1000).coerceAtLeast(0L)
            if (ms >= player.duration) {
                pause()
                return
            }
            jumpUs = ms * 1000
            jumpNs = System.nanoTime()
            player.seekTo(ms, MediaPlayer.SEEK_CLOSEST)
            player.start()
        } catch (_: Exception) {
        }
    }

    fun pause() {
        try {
            if (player.isPlaying) player.pause()
        } catch (_: Exception) {
        }
    }

    fun close() {
        player.release()
    }

    companion object {
        /** Null when the clip has no sound or the phone cannot play it. */
        fun open(context: Context, uri: Uri): ClipSound? {
            val player = MediaPlayer()
            try {
                player.setAudioAttributes(
                    AudioAttributes.Builder()
                        .setUsage(AudioAttributes.USAGE_MEDIA)
                        .setContentType(AudioAttributes.CONTENT_TYPE_MOVIE)
                        .build(),
                )
                player.setDataSource(context, uri)
                player.prepare()
                if (player.trackInfo.any { it.trackType == MediaPlayer.TrackInfo.MEDIA_TRACK_TYPE_AUDIO }) {
                    return ClipSound(player)
                }
            } catch (_: Exception) {
            }
            player.release()
            return null
        }
    }
}

/** Says which moment of the clip must be on screen now. Runs alone, or follows the sound when there is one. */
class PlayClock {
    private var baseUs = 0L
    private var baseNs = 0L
    private var heardUs = -1L
    private var heardNs = 0L

    fun start(clipUs: Long, nowNs: Long) {
        baseUs = clipUs
        baseNs = nowNs
        heardUs = -1L
        heardNs = nowNs
    }

    fun timeUs(nowNs: Long): Long = baseUs + (nowNs - baseNs) / 1000

    fun follow(soundUs: Long, nowNs: Long) {
        if (soundUs != heardUs) {
            heardUs = soundUs
            heardNs = nowNs
        } else if (nowNs - heardNs > 1_000_000_000L) {
            return // The sound is stuck: do not freeze the picture with it.
        }
        val error = soundUs - timeUs(nowNs)
        // The player reports its position in small jumps, so a small difference is corrected slowly.
        baseUs += if (abs(error) > 80_000L) error else error / 20
    }
}
