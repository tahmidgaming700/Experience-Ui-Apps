package com.experience.faceunlock.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalLifecycleOwner
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.camera.view.PreviewView
import com.experience.faceunlock.FacePrefs
import com.experience.faceunlock.camera.FaceScanner
import com.experience.faceunlock.logic.FaceTemplate
import com.experience.faceunlock.service.ScreenUnlockService
import com.experience.faceunlock.store.SecureTemplateStore

private enum class Stage { SCANNING, SAVED, TOO_FEW }

private const val ENROLL_FRAMES = 8
private const val ENROLL_MIN_FRAMES = 4
private const val ENROLL_TIMEOUT_MS = 8000L

/**
 * Enrolment: shows the front-camera preview, collects several usable frames, averages them into one
 * [FaceTemplate] and stores it encrypted on-device. On success it turns face unlock on and starts
 * the screen-on watcher. Frames never leave memory; only the derived template is persisted.
 */
@Composable
fun EnrollScreen(onDone: () -> Unit) {
    val context = LocalContext.current
    val owner = LocalLifecycleOwner.current
    val previewView = remember { PreviewView(context).apply { scaleType = PreviewView.ScaleType.FILL_CENTER } }
    var stage by remember { mutableStateOf(Stage.SCANNING) }
    var captured by remember { mutableStateOf(0) }

    LaunchedEffect(Unit) {
        val scanner = FaceScanner(context)
        try {
            val frames = scanner.collect(
                owner = owner,
                requireEyesOpen = false, // gather geometry; liveness is enforced at unlock time
                count = ENROLL_FRAMES,
                timeoutMs = ENROLL_TIMEOUT_MS,
                previewView = previewView,
            )
            captured = frames.size
            if (frames.size >= ENROLL_MIN_FRAMES) {
                val template = FaceTemplate.average(frames)
                SecureTemplateStore(context).save(template)
                FacePrefs(context).enabled = true
                ScreenUnlockService.start(context)
                stage = Stage.SAVED
            } else {
                stage = Stage.TOO_FEW
            }
        } catch (e: Throwable) {
            stage = Stage.TOO_FEW
        } finally {
            scanner.close()
        }
    }

    Column(
        Modifier.fillMaxSize().padding(24.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(20.dp, Alignment.CenterVertically),
    ) {
        Box(
            Modifier.fillMaxWidth().aspectRatio(0.75f).clip(RoundedCornerShape(24.dp)),
            contentAlignment = Alignment.Center,
        ) {
            AndroidView(factory = { previewView }, modifier = Modifier.fillMaxSize())
        }
        when (stage) {
            Stage.SCANNING -> {
                CircularProgressIndicator()
                Text("Hold still and look at the screen", style = MaterialTheme.typography.titleMedium)
                Text(
                    "Keep your face inside the frame. Captured $captured/$ENROLL_FRAMES frames.",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            Stage.SAVED -> {
                Text("Face enrolled", style = MaterialTheme.typography.titleLarge)
                Text(
                    "Look-to-unlock is on. Your PIN or pattern is still required as the backup.",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Button(onClick = onDone) { Text("Done") }
            }
            Stage.TOO_FEW -> {
                Text("Couldn't get a clear read", style = MaterialTheme.typography.titleLarge)
                Text(
                    "Not enough frames. Try again in good light with your whole face in the frame.",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Button(onClick = onDone) { Text("Close") }
            }
        }
    }
}
