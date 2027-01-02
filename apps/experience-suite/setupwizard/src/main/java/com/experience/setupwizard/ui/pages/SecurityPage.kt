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
import androidx.compose.material.icons.outlined.Security
import androidx.compose.material.icons.outlined.Shield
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
import com.experience.setupwizard.ui.PageLayout
import com.experience.setupwizard.ui.setScreenLockIntent
import com.experience.setupwizard.ui.tryStart

/**
 * Screen-lock step. Launches the system "set a new screen lock" screen (PIN / pattern /
 * password). The PIN/pattern is the phone's real credential — the next step (Face Unlock)
 * is only a convenience on top of it.
 */
@Composable
fun SecurityPage(vm: SetupViewModel) {
    val context = LocalContext.current
    val secure by vm.deviceSecure.collectAsState()

    PageLayout(Icons.Outlined.Shield, stringResource(R.string.security_title), stringResource(R.string.security_desc)) {
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(bottom = 16.dp)) {
            GlassCard {
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    Icon(
                        if (secure) Icons.Outlined.Verified else Icons.Outlined.Security,
                        contentDescription = null,
                        tint = if (secure) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.size(28.dp),
                    )
                    Spacer(Modifier.size(16.dp))
                    Text(
                        stringResource(if (secure) R.string.security_set else R.string.security_not_set),
                        style = MaterialTheme.typography.titleMedium,
                    )
                }
            }
            Spacer(Modifier.height(20.dp))
            Button(
                onClick = {
                    context.tryStart(setScreenLockIntent())
                    vm.refreshSecurity()
                },
                shape = ExperienceShape.pill,
                modifier = Modifier.heightIn(min = 56.dp),
            ) {
                Icon(Icons.Outlined.Shield, contentDescription = null)
                Spacer(Modifier.size(8.dp))
                Text(
                    stringResource(if (secure) R.string.change_screen_lock else R.string.set_screen_lock),
                    style = MaterialTheme.typography.titleMedium,
                )
            }
        }
    }
}
