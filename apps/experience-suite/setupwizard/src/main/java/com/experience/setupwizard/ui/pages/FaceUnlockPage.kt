package com.experience.setupwizard.ui.pages

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Verified
import androidx.compose.material.icons.outlined.Visibility
import androidx.compose.material3.Button
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.experience.design.components.GlassCard
import com.experience.design.theme.ExperienceShape
import com.experience.setupwizard.R
import com.experience.setupwizard.SetupViewModel
import com.experience.setupwizard.ui.PageLayout
import com.experience.setupwizard.ui.faceUnlockEnrollIntent
import com.experience.setupwizard.ui.tryStart

/**
 * Face Unlock enrolment. The owner's fingerprint sensor is dead hardware, so EarthOS
 * offers camera look-to-unlock instead of a fingerprint step. Launches the standalone
 * EarthOS Face Unlock app's enrolment; if it can't be reached, a "set up later in
 * Settings" fallback is shown. Carries the honest convenience-grade note.
 */
@Composable
fun FaceUnlockPage(vm: SetupViewModel) {
    val context = LocalContext.current
    val started by vm.faceEnrollStarted.collectAsState()
    val intent = faceUnlockEnrollIntent(context)

    PageLayout(Icons.Outlined.Visibility, stringResource(R.string.face_title), stringResource(R.string.face_desc)) {
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(bottom = 16.dp)) {
            GlassCard {
                Column {
                    Text(stringResource(R.string.face_how_title), style = MaterialTheme.typography.titleMedium)
                    Spacer(Modifier.height(6.dp))
                    Text(
                        stringResource(R.string.face_how_desc),
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
            Spacer(Modifier.height(16.dp))
            // Honest framing: convenience-grade, PIN stays required, matching is on-device.
            GlassCard {
                Text(
                    stringResource(R.string.face_honest_note),
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            Spacer(Modifier.height(20.dp))
            if (intent != null) {
                Button(
                    onClick = {
                        if (context.tryStart(intent)) vm.onFaceEnrollStarted()
                        else vm.showMessage(context.getString(R.string.face_unavailable))
                    },
                    shape = ExperienceShape.pill,
                    modifier = Modifier.heightIn(min = 56.dp),
                ) {
                    Icon(Icons.Outlined.Visibility, contentDescription = null)
                    Spacer(Modifier.size(8.dp))
                    Text(stringResource(R.string.face_enroll), style = MaterialTheme.typography.titleMedium)
                }
                if (started) {
                    Spacer(Modifier.height(16.dp))
                    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                        Icon(Icons.Outlined.Verified, contentDescription = null, tint = MaterialTheme.colorScheme.primary)
                        Spacer(Modifier.size(8.dp))
                        Text(stringResource(R.string.face_enrolled_status), style = MaterialTheme.typography.bodyLarge)
                    }
                }
            } else {
                // Fallback: Face Unlock app isn't installed.
                Text(
                    stringResource(R.string.face_unavailable),
                    style = MaterialTheme.typography.bodyLarge,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    textAlign = TextAlign.Start,
                )
            }
        }
    }
}
