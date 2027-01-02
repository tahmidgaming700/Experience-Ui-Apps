package com.experience.setupwizard.ui.pages

import android.provider.Settings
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
import androidx.compose.material.icons.outlined.CloudOff
import androidx.compose.material.icons.outlined.SignalWifiOff
import androidx.compose.material.icons.outlined.Wifi
import androidx.compose.material3.Button
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import android.content.Intent
import com.experience.design.components.GlassCard
import com.experience.design.theme.ExperienceShape
import com.experience.setupwizard.R
import com.experience.setupwizard.SetupViewModel
import com.experience.setupwizard.model.NetworkStatus
import com.experience.setupwizard.ui.PageLayout
import com.experience.setupwizard.ui.tryStart

/** Simple network step: shows the current connection and opens the system Wi-Fi picker. */
@Composable
fun NetworkPage(vm: SetupViewModel) {
    val context = LocalContext.current
    val status by vm.network.collectAsState()

    val (icon: ImageVector, label: String, color) = when (status) {
        NetworkStatus.ONLINE -> Triple(Icons.Outlined.Wifi, stringResource(R.string.network_online), MaterialTheme.colorScheme.primary)
        NetworkStatus.NO_INTERNET -> Triple(Icons.Outlined.CloudOff, stringResource(R.string.network_no_internet), MaterialTheme.colorScheme.error)
        NetworkStatus.OFFLINE -> Triple(Icons.Outlined.SignalWifiOff, stringResource(R.string.network_offline), MaterialTheme.colorScheme.onSurfaceVariant)
    }

    PageLayout(Icons.Outlined.Wifi, stringResource(R.string.network_title), stringResource(R.string.network_desc)) {
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(bottom = 16.dp)) {
            GlassCard {
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    Icon(icon, contentDescription = null, tint = color, modifier = Modifier.size(28.dp))
                    Spacer(Modifier.size(16.dp))
                    Text(label, style = MaterialTheme.typography.titleMedium)
                }
            }
            Spacer(Modifier.height(20.dp))
            Button(
                onClick = {
                    if (!context.tryStart(Intent(Settings.ACTION_WIFI_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))) {
                        context.tryStart(Intent(Settings.ACTION_WIRELESS_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                    }
                    vm.refreshNetwork()
                },
                shape = ExperienceShape.pill,
                modifier = Modifier.heightIn(min = 56.dp),
            ) {
                Icon(Icons.Outlined.Wifi, contentDescription = null)
                Spacer(Modifier.size(8.dp))
                Text(stringResource(R.string.open_wifi_settings), style = MaterialTheme.typography.titleMedium)
            }
            Spacer(Modifier.height(16.dp))
            Row(Modifier.fillMaxWidth().padding(horizontal = 4.dp), horizontalArrangement = Arrangement.Start) {
                Text(
                    stringResource(R.string.network_note),
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
    }
}
