package com.hebreuosint.monitor.util

import java.time.Duration
import java.time.Instant
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale

/** Time helpers — all displayed times use Tehran time (Asia/Tehran). */
object TimeFormat {

    private val TEHRAN: ZoneId = ZoneId.of("Asia/Tehran")
    private val timeFmt = DateTimeFormatter.ofPattern("HH:mm", Locale.US)
    private val dateTimeFmt = DateTimeFormatter.ofPattern("yyyy/MM/dd HH:mm", Locale.US)

    private val faDigits = charArrayOf('۰', '۱', '۲', '۳', '۴', '۵', '۶', '۷', '۸', '۹')

    fun toFaDigits(input: String): String {
        val sb = StringBuilder(input.length)
        for (ch in input) {
            if (ch in '0'..'9') sb.append(faDigits[ch - '0']) else sb.append(ch)
        }
        return sb.toString()
    }

    fun parseIso(iso: String?): OffsetDateTime? {
        if (iso.isNullOrBlank()) return null
        return try {
            OffsetDateTime.parse(iso)
        } catch (e: Exception) {
            try {
                Instant.parse(iso).atOffset(java.time.ZoneOffset.UTC)
            } catch (e2: Exception) {
                null
            }
        }
    }

    fun relative(iso: String?): String {
        val dt = parseIso(iso) ?: return "زمان نامشخص"
        val now = Instant.now()
        val then = dt.toInstant()
        val diff = Duration.between(then, now)
        val mins = diff.toMinutes()
        val d = when {
            mins < 0 -> "لحظه‌ای پیش"
            mins < 1 -> "همین حالا"
            mins < 60 -> "${toFaDigits(mins.toString())} دقیقه پیش"
            mins < 24 * 60 -> "${toFaDigits((mins / 60).toString())} ساعت پیش"
            mins < 7 * 24 * 60 -> "${toFaDigits((mins / (24 * 60)).toString())} روز پیش"
            else -> dt.atZoneSameInstant(TEHRAN).format(dateTimeFmt)
        }
        return d
    }

    fun tehranTime(iso: String?): String {
        val dt = parseIso(iso) ?: return "—"
        return toFaDigits(dt.atZoneSameInstant(TEHRAN).format(timeFmt))
    }

    fun tehranDateTime(iso: String?): String {
        val dt = parseIso(iso) ?: return "—"
        return toFaDigits(dt.atZoneSameInstant(TEHRAN).format(dateTimeFmt))
    }

    fun epochTehranDateTime(epochMs: Long): String {
        if (epochMs <= 0L) return "—"
        val dt = Instant.ofEpochMilli(epochMs).atZone(TEHRAN)
        return toFaDigits(dt.format(dateTimeFmt))
    }
}
