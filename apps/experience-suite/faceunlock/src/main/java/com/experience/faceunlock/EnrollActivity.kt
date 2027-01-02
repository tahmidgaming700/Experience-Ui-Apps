package com.experience.faceunlock

import android.Manifest
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.Surface
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import com.experience.design.components.PermissionGate
import com.experience.design.theme.ExperienceTheme
import com.experience.faceunlock.ui.EnrollScreen

/** Front-camera enrolment. Gated on CAMERA; captures a few frames and stores the derived template. */
class EnrollActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge()
        super.onCreate(savedInstanceState)
        setContent {
            ExperienceTheme {
                Surface(Modifier.fillMaxSize()) {
                    Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                        PermissionGate(
                            listOf(Manifest.permission.CAMERA),
                            rationaleTitle = "Camera",
                            rationale = "Face Unlock needs the front camera to enrol your face. Images are processed on this phone and never uploaded.",
                        ) {
                            EnrollScreen(onDone = { finish() })
                        }
                    }
                }
            }
        }
    }
}
