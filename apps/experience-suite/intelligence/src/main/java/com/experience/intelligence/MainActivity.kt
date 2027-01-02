package com.experience.intelligence

import androidx.compose.runtime.Composable
import com.experience.design.ExperienceActivity
import com.experience.intelligence.ui.IntelligenceApp

/** The EarthOS Intelligence assistant — a single-screen chat app on the shared EarthOS theme. */
class MainActivity : ExperienceActivity() {
    @Composable
    override fun Content() {
        IntelligenceApp()
    }
}
