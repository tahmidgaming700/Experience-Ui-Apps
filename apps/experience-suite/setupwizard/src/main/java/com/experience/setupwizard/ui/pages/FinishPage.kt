package com.experience.setupwizard.ui.pages

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.AutoAwesome
import androidx.compose.material.icons.outlined.Language
import androidx.compose.material.icons.outlined.Shield
import androidx.compose.material.icons.outlined.TaskAlt
import androidx.compose.material.icons.outlined.Visibility
import androidx.compose.material.icons.outlined.Wifi
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import com.experience.design.components.GroupedRow
import com.experience.setupwizard.R
import com.experience.setupwizard.SetupViewModel
import com.experience.setupwizard.model.NetworkStatus
import com.experience.setupwizard.ui.EarthSpark

/** Final summary. The Finish button lives in the wizard's bottom bar. */
@Composable
fun FinishPage(vm: SetupViewModel) {
    val network by vm.network.collectAsState()
    val secure by vm.deviceSecure.collectAsState()
    val faceStarted by vm.faceEnrollStarted.collectAsState()
    val intelligenceStarted by vm.intelligenceStarted.collectAsState()
    val locale = vm.chosenLocale()

    val networkValue = stringResource(
        when (network) {
            NetworkStatus.ONLINE -> R.string.network_online
            NetworkStatus.NO_INTERNET -> R.string.network_no_internet
            NetworkStatus.OFFLINE -> R.string.network_offline
        },
    )
    val setUp = stringResource(R.string.value_set_up)
    val notSet = stringResource(R.string.value_not_set)
    val skipped = stringResource(R.string.value_skipped)

    data class Summary(val title: String, val value: String, val icon: ImageVector)
    val rows = buildList {
        add(Summary(stringResource(R.string.summary_language), locale.getDisplayName(locale), Icons.Outlined.Language))
        add(Summary(stringResource(R.string.summary_network), networkValue, Icons.Outlined.Wifi))
        add(Summary(stringResource(R.string.summary_screen_lock), if (secure) setUp else notSet, Icons.Outlined.Shield))
        if (vm.faceUnlockInstalled) {
            add(Summary(stringResource(R.string.summary_face_unlock), if (faceStarted) setUp else skipped, Icons.Outlined.Visibility))
        }
        if (vm.intelligenceInstalled) {
            add(Summary(stringResource(R.string.summary_intelligence), if (intelligenceStarted) setUp else skipped, Icons.Outlined.AutoAwesome))
        }
    }

    Column(
        Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 24.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Spacer(Modifier.height(16.dp))
        EarthSpark(size = 104.dp)
        Spacer(Modifier.height(20.dp))
        Text(stringResource(R.string.finish_title), style = MaterialTheme.typography.displaySmall)
        Spacer(Modifier.height(8.dp))
        Text(
            stringResource(R.string.finish_desc),
            style = MaterialTheme.typography.bodyLarge,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        Spacer(Modifier.height(24.dp))
        rows.forEachIndexed { i, row ->
            GroupedRow(row.title, i, rows.size, summary = row.value, icon = row.icon)
        }
        Spacer(Modifier.height(20.dp))
        Row(Modifier.fillMaxWidth().padding(4.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.Start) {
            Icon(Icons.Outlined.TaskAlt, contentDescription = null, tint = MaterialTheme.colorScheme.primary)
            Spacer(Modifier.size(8.dp))
            Text(stringResource(R.string.finish_cta), style = MaterialTheme.typography.bodyLarge)
        }
        Spacer(Modifier.height(16.dp))
    }
}
