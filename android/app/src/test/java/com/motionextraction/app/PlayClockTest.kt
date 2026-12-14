package com.motionextraction.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class PlayClockTest {
    private val ms = 1_000_000L

    @Test
    fun runsInRealTimeWithoutSound() {
        val clock = PlayClock()
        clock.start(2_000_000L, 5_000 * ms)
        assertEquals(2_500_000L, clock.timeUs(5_500 * ms))
    }

    @Test
    fun jumpsToTheSoundWhenFarAway() {
        val clock = PlayClock()
        clock.start(0L, 0L)
        clock.follow(700_000L, 1_000 * ms)
        assertEquals(700_000L, clock.timeUs(1_000 * ms))
    }

    @Test
    fun smallJitterMovesTheClockOnlyALittle() {
        val clock = PlayClock()
        clock.start(0L, 0L)
        clock.follow(1_020_000L, 1_000 * ms)
        assertEquals(1_001_000L, clock.timeUs(1_000 * ms))
    }

    @Test
    fun stuckSoundDoesNotFreezeThePicture() {
        val clock = PlayClock()
        clock.start(0L, 0L)
        for (t in 0L..3_000L step 10L) clock.follow(0L, t * ms)
        assertTrue(clock.timeUs(3_000 * ms) > 1_900_000L)
    }
}
