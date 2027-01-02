package com.experience.setupwizard.ui.pages

import androidx.compose.foundation.layout.Arrangement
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
import androidx.compose.material.icons.outlined.AutoAwesome
import androidx.compose.material.icons.outlined.Verified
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
import androidx.compose.ui.unit.dp
import com.experience.design.components.GlassCard
import com.experience.design.theme.ExperienceShape
import com.experience.setupwizard.R
import com.experience.setupwizard.SetupViewModel
import com.experience.setupwizard.ui.EarthSpark
import com.experience.setupwizard.ui.PageLayout
import com.experience.setupwizard.ui.intelligenceOnboardingIntent
import com.experience.setupwizard.ui.tryStart

/**
 * EarthOS Intelligence intro: the Claude-powered assistant. Offers an optional deep-link
 * into the Intelligence app's onboarding ("add your API key"); the wizard never collects
 * the key itself. "Set up later" (the Skip action in the bottom bar) leaves it for Settings.
 */
@Composable
fun IntelligencePage(vm: SetupViewModel) {
    val context = LocalContext.current
    val started by vm.intelligenceStarted.collectAsState()
    val intent = intelligenceOnboardingIntent(context)

    PageLayout(Icons.Outlined.AutoAwesome, stringResource(R.string.intelligence_title), stringResource(R.string.intelligence_desc)) {
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(bottom = 16.dp)) {
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.Center) {
                EarthSpark(size = 96.dp)
            }
            Spacer(Modifier.height(16.dp))
            GlassCard {
                Column {
                    Point(stringResource(R.string.intelligence_point_private))
                    Spacer(Modifier.height(10.dp))
                    Point(stringResource(R.string.intelligence_point_ready))
                }
            }
            Spacer(Modifier.height(20.dp))
            if (intent != null) {
                Button(
                    onClick = {
                        if (context.tryStart(intent)) vm.onIntelligenceStarted()
                        else vm.showMessage(context.getString(R.string.intelligence_unavailable))
                    },
                    shape = ExperienceShape.pill,
                    modifier = Modifier.heightIn(min = 56.dp),
                ) {
                    Icon(Icons.Outlined.AutoAwesome, contentDescription = null)
                    Spacer(Modifier.size(8.dp))
                    Text(stringResource(R.string.intelligence_add_key), style = MaterialTheme.typography.titleMedium)
                }
                if (started) {
                    Spacer(Modifier.height(16.dp))
                    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                        Icon(Icons.Outlined.Verified, contentDescription = null, tint = MaterialTheme.colorScheme.primary)
                        Spacer(Modifier.size(8.dp))
                        Text(stringResource(R.string.intelligence_opened_status), style = MaterialTheme.typography.bodyLarge)
                    }
                }
            } else {
                Text(
                    stringResource(R.string.intelligence_unavailable),
                    style = MaterialTheme.typography.bodyLarge,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
    }
}

@Composable
private fun Point(text: String) {
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.Top) {
        Icon(Icons.Outlined.Verified, contentDescription = null, tint = MaterialTheme.colorScheme.primary, modifier = Modifier.size(20.dp))
        Spacer(Modifier.size(12.dp))
        Text(text, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}
