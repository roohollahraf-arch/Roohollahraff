package com.hebreuosint.monitor.ui.theme

import androidx.compose.ui.graphics.Color

// OSINT dark palette — deep navy background, slate cards, crisp accents.
val Bg = Color(0xFF0B1020)
val Surface = Color(0xFF131B31)
val SurfaceVariant = Color(0xFF1B2542)
val SurfaceHigh = Color(0xFF222E52)
val Primary = Color(0xFF4F8CFF)
val Secondary = Color(0xFF22D3EE)
val TextPrimary = Color(0xFFE6ECF7)
val TextSecondary = Color(0xFF94A3B8)
val Critical = Color(0xFFFF3B4E)
val High = Color(0xFFFF9F1C)
val Medium = Color(0xFFFFD166)
val Supplemental = Color(0xFF8A94A8)
val Outline = Color(0xFF2B375C)
val Success = Color(0xFF34D399)
val AccentX = Color(0xFFE2E8F0)
val AccentYoutube = Color(0xFFFF5252)

fun priorityColor(priority: String): Color = when (priority) {
    "critical" -> Critical
    "high" -> High
    "medium" -> Medium
    else -> Supplemental
}

fun sourceTypeColor(sourceType: String): Color = when (sourceType) {
    "youtube" -> AccentYoutube
    "x" -> AccentX
    else -> AccentX
}
