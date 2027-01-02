package com.experience.faceunlock.camera

import android.annotation.SuppressLint
import android.content.Context
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageProxy
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.core.content.ContextCompat
import androidx.lifecycle.LifecycleOwner
import com.google.mlkit.vision.common.InputImage
import com.google.mlkit.vision.face.FaceDetector
import kotlinx.coroutines.channels.awaitClose
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.callbackFlow
import kotlinx.coroutines.flow.transformWhile
import kotlinx.coroutines.withTimeoutOrNull
import java.util.concurrent.Executors

/**
 * Binds the FRONT camera as a CameraX [ImageAnalysis] stream and emits one [FloatArray] embedding
 * per usable frame (largest detected face, passing the optional eyes-open gate). Used by both
 * enrolment (collect a few frames → average → store) and the unlock service (collect a few frames →
 * match). The detector and analysis executor are released when the flow collector stops.
 *
 * Nothing here writes to disk or the network; frames are processed in memory and discarded.
 */
class FaceScanner(private val context: Context) {

    private val detectorClient: FaceDetector =
        com.google.mlkit.vision.face.FaceDetection.getClient(FaceDetection.options())

    /**
     * A cold flow of per-frame embeddings. Optionally renders the preview into [previewView]
     * (enrolment UI); pass null to scan without any on-screen preview (the unlock service).
     */
    @SuppressLint("UnsafeOptInUsageError")
    @androidx.annotation.OptIn(androidx.camera.core.ExperimentalGetImage::class)
    fun embeddings(
        owner: LifecycleOwner,
        requireEyesOpen: Boolean,
        previewView: PreviewView? = null,
    ): Flow<FloatArray> = callbackFlow {
        val mainExecutor = ContextCompat.getMainExecutor(context)
        val analysisExecutor = Executors.newSingleThreadExecutor()
        val providerFuture = ProcessCameraProvider.getInstance(context)

        val analysis = ImageAnalysis.Builder()
            .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
            .build()
        analysis.setAnalyzer(analysisExecutor) { proxy -> process(proxy, requireEyesOpen) { emb -> trySend(emb) } }

        var provider: ProcessCameraProvider? = null
        providerFuture.addListener({
            runCatching {
                val p = providerFuture.get()
                provider = p
                val selector = CameraSelector.Builder().requireLensFacing(CameraSelector.LENS_FACING_FRONT).build()
                p.unbindAll()
                if (previewView != null) {
                    val preview = Preview.Builder().build().also { it.setSurfaceProvider(previewView.surfaceProvider) }
                    p.bindToLifecycle(owner, selector, preview, analysis)
                } else {
                    p.bindToLifecycle(owner, selector, analysis)
                }
            }.onFailure { close(it) }
        }, mainExecutor)

        awaitClose {
            runCatching { provider?.unbindAll() }
            analysisExecutor.shutdown()
        }
    }

    @SuppressLint("UnsafeOptInUsageError")
    @androidx.annotation.OptIn(androidx.camera.core.ExperimentalGetImage::class)
    private fun process(proxy: ImageProxy, requireEyesOpen: Boolean, onEmbedding: (FloatArray) -> Unit) {
        val media = proxy.image
        if (media == null) { proxy.close(); return }
        val image = InputImage.fromMediaImage(media, proxy.imageInfo.rotationDegrees)
        detectorClient.process(image)
            .addOnSuccessListener { faces ->
                faces.maxByOrNull { it.boundingBox.width() * it.boundingBox.height() }
                    ?.let { FaceDetection.embedding(it, requireEyesOpen) }
                    ?.let(onEmbedding)
            }
            .addOnCompleteListener { proxy.close() }
    }

    fun close() {
        runCatching { detectorClient.close() }
    }

    /**
     * Collects up to [count] usable embeddings (or until [timeoutMs] elapses), then stops the
     * camera. Returns whatever was gathered — the caller decides whether that is enough. On timeout
     * the partial list is returned rather than throwing.
     */
    suspend fun collect(
        owner: LifecycleOwner,
        requireEyesOpen: Boolean,
        count: Int,
        timeoutMs: Long,
        previewView: PreviewView? = null,
    ): List<FloatArray> {
        val gathered = ArrayList<FloatArray>(count)
        withTimeoutOrNull(timeoutMs) {
            embeddings(owner, requireEyesOpen, previewView)
                .transformWhile { emb ->
                    gathered.add(emb)
                    emit(emb)
                    gathered.size < count
                }
                .collect { }
        }
        return gathered.toList()
    }
}
