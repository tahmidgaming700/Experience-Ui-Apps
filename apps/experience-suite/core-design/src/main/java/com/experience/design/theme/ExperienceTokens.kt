package com.experience.design.theme

import androidx.compose.animation.core.FiniteAnimationSpec
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.spring
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Shapes
import androidx.compose.material3.Typography
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.experience.design.R

/**
 * One UI-inspired shape scale: large, soft radii; grouped lists read as one rounded
 * glass card with fine separators.
 */
val ExperienceShapes = Shapes(
    extraSmall = RoundedCornerShape(10.dp),
    small = RoundedCornerShape(14.dp),
    medium = RoundedCornerShape(22.dp),
    large = RoundedCornerShape(28.dp),
    extraLarge = RoundedCornerShape(36.dp),
)

object ExperienceShape {
    val pill = RoundedCornerShape(percent = 50)
    val hero = RoundedCornerShape(32.dp)
    /** Floating glass bars (dock, bottom bars, drawer chrome). */
    val bar = RoundedCornerShape(30.dp)
    val card = RoundedCornerShape(26.dp)
    /** Corner radius of grouped cards. */
    val GROUP_RADIUS = 26.dp
    // A group is one continuous card: only its outer corners are rounded.
    val listTop = RoundedCornerShape(topStart = 26.dp, topEnd = 26.dp, bottomStart = 0.dp, bottomEnd = 0.dp)
    val listMiddle = RoundedCornerShape(0.dp)
    val listBottom = RoundedCornerShape(topStart = 0.dp, topEnd = 0.dp, bottomStart = 26.dp, bottomEnd = 26.dp)
    val listSingle = RoundedCornerShape(26.dp)

    /** Shape for item [index] of [count] in a grouped (segmented) list. */
    fun grouped(index: Int, count: Int) = when {
        count <= 1 -> listSingle
        index == 0 -> listTop
        index == count - 1 -> listBottom
        else -> listMiddle
    }
}

/**
 * Type: Poppins (OFL; a geometric face in the spirit of One UI's SamsungOne) for
 * display, headline and title roles; the platform sans-serif for body and labels so
 * the system font chosen in Experience Settings still applies to running text.
 */
val ExperienceDisplayFamily = FontFamily(
    Font(R.font.poppins_regular, FontWeight.Normal),
    Font(R.font.poppins_medium, FontWeight.Medium),
    Font(R.font.poppins_semibold, FontWeight.SemiBold),
)
private val Display = ExperienceDisplayFamily
private val Sans = FontFamily.SansSerif

val ExperienceTypography = Typography(
    displayLarge = TextStyle(fontFamily = Display, fontWeight = FontWeight.Medium, fontSize = 57.sp, lineHeight = 64.sp, letterSpacing = (-0.5).sp),
    displayMedium = TextStyle(fontFamily = Display, fontWeight = FontWeight.Medium, fontSize = 45.sp, lineHeight = 52.sp, letterSpacing = (-0.25).sp),
    displaySmall = TextStyle(fontFamily = Display, fontWeight = FontWeight.Medium, fontSize = 36.sp, lineHeight = 44.sp),
    headlineLarge = TextStyle(fontFamily = Display, fontWeight = FontWeight.SemiBold, fontSize = 34.sp, lineHeight = 42.sp, letterSpacing = (-0.25).sp),
    headlineMedium = TextStyle(fontFamily = Display, fontWeight = FontWeight.SemiBold, fontSize = 28.sp, lineHeight = 36.sp),
    headlineSmall = TextStyle(fontFamily = Display, fontWeight = FontWeight.SemiBold, fontSize = 24.sp, lineHeight = 32.sp),
    titleLarge = TextStyle(fontFamily = Display, fontWeight = FontWeight.SemiBold, fontSize = 22.sp, lineHeight = 28.sp),
    titleMedium = TextStyle(fontFamily = Display, fontWeight = FontWeight.Medium, fontSize = 17.sp, lineHeight = 24.sp, letterSpacing = 0.1.sp),
    titleSmall = TextStyle(fontFamily = Display, fontWeight = FontWeight.Medium, fontSize = 14.sp, lineHeight = 20.sp, letterSpacing = 0.1.sp),
    bodyLarge = TextStyle(fontFamily = Sans, fontWeight = FontWeight.Normal, fontSize = 16.sp, lineHeight = 24.sp, letterSpacing = 0.15.sp),
    bodyMedium = TextStyle(fontFamily = Sans, fontWeight = FontWeight.Normal, fontSize = 14.sp, lineHeight = 20.sp, letterSpacing = 0.2.sp),
    bodySmall = TextStyle(fontFamily = Sans, fontWeight = FontWeight.Normal, fontSize = 12.sp, lineHeight = 16.sp, letterSpacing = 0.3.sp),
    labelLarge = TextStyle(fontFamily = Display, fontWeight = FontWeight.Medium, fontSize = 14.sp, lineHeight = 20.sp, letterSpacing = 0.1.sp),
    labelMedium = TextStyle(fontFamily = Display, fontWeight = FontWeight.Medium, fontSize = 12.sp, lineHeight = 16.sp, letterSpacing = 0.3.sp),
    labelSmall = TextStyle(fontFamily = Display, fontWeight = FontWeight.Medium, fontSize = 11.sp, lineHeight = 16.sp, letterSpacing = 0.4.sp),
)

/**
 * Ten-foot type scale used on Android TV only (ExperienceTheme picks it when the app runs
 * on a TV): body text at least 16sp and labels at least 14sp, read from a sofa. Phones and
 * tablets keep [ExperienceTypography].
 */
val ExperienceTvTypography = ExperienceTypography.copy(
    titleSmall = ExperienceTypography.titleSmall.copy(fontSize = 16.sp, lineHeight = 22.sp),
    bodyLarge = ExperienceTypography.bodyLarge.copy(fontSize = 18.sp, lineHeight = 26.sp),
    bodyMedium = ExperienceTypography.bodyMedium.copy(fontSize = 16.sp, lineHeight = 22.sp),
    bodySmall = ExperienceTypography.bodySmall.copy(fontSize = 16.sp, lineHeight = 22.sp),
    labelLarge = ExperienceTypography.labelLarge.copy(fontSize = 16.sp, lineHeight = 22.sp),
    labelMedium = ExperienceTypography.labelMedium.copy(fontSize = 14.sp, lineHeight = 20.sp),
    labelSmall = ExperienceTypography.labelSmall.copy(fontSize = 14.sp, lineHeight = 18.sp),
)

/**
 * Expressive motion: spring-based physics for spatial (position/size) and effects
 * (colour/alpha) changes, in fast / default / slow speeds.
 */
object ExperienceMotion {
    fun <T> fastSpatial(): FiniteAnimationSpec<T> = spring(dampingRatio = 0.6f, stiffness = 800f)
    fun <T> defaultSpatial(): FiniteAnimationSpec<T> = spring(dampingRatio = 0.8f, stiffness = 380f)
    fun <T> slowSpatial(): FiniteAnimationSpec<T> = spring(dampingRatio = 0.8f, stiffness = 200f)
    fun <T> fastEffects(): FiniteAnimationSpec<T> = spring(dampingRatio = 1f, stiffness = 3800f)
    fun <T> defaultEffects(): FiniteAnimationSpec<T> = spring(dampingRatio = 1f, stiffness = 1600f)
    fun <T> slowEffects(): FiniteAnimationSpec<T> = spring(dampingRatio = 1f, stiffness = Spring.StiffnessMediumLow)
}

/** Spacing scale (4dp grid). */
object Spacing {
    val xs = 4.dp
    val s = 8.dp
    val m = 12.dp
    val l = 16.dp
    val xl = 24.dp
    val xxl = 32.dp
    /** Minimum accessible touch target. */
    val touchTarget = 48.dp
}
