package com.experience.setupwizard.ui.pages

import android.app.Activity
import android.content.Context
import android.content.ContextWrapper
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.AccountCircle
import androidx.compose.material.icons.outlined.CheckCircle
import androidx.compose.material.icons.outlined.PersonAdd
import androidx.compose.material.icons.outlined.Wifi
import androidx.compose.material.icons.outlined.WifiOff
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import com.experience.design.components.EmptyState
import com.experience.design.components.GroupedRow
import com.experience.design.components.SectionHeader
import com.experience.design.theme.ExperienceShape
import com.experience.setupwizard.GoogleAccountState
import com.experience.setupwizard.SetupViewModel
import com.experience.setupwizard.model.GoogleSignIn
import com.experience.setupwizard.model.NetworkStatus
import com.experience.setupwizard.model.SetupPage
import com.experience.setupwizard.ui.PageLayout

/**
 * Google account step (only in the flow when Google Play services and its "com.google"
 * authenticator are present). Signing in is handed to Google's own screens through
 * AccountManager.addAccount: the wizard never asks for a password itself.
 */
@Composable
fun GoogleAccountPage(vm: SetupViewModel) {
    val context = LocalContext.current
    val state by vm.google.collectAsState()
    // Follow the network while the page is shown (e.g. Wi-Fi connecting a moment late).
    DisposableEffect(Unit) {
        val cm = context.getSystemService(ConnectivityManager::class.java)
        val callback = object : ConnectivityManager.NetworkCallback() {
            override fun onAvailable(network: Network) = vm.refreshNetwork()
            override fun onLost(network: Network) = vm.refreshNetwork()
            override fun onCapabilitiesChanged(network: Network, caps: NetworkCapabilities) = vm.refreshNetwork()
        }
        val registered = cm != null && runCatching { cm.registerDefaultNetworkCallback(callback) }.isSuccess
        vm.refreshNetwork()
        onDispose { if (registered) runCatching { cm?.unregisterNetworkCallback(callback) } }
    }
    GoogleAccountContent(
        state = state,
        onSignIn = { context.findActivity()?.let(vm::signInToGoogle) },
        onWifi = { vm.backTo(SetupPage.WIFI) },
    )
}

@Composable
fun GoogleAccountContent(state: GoogleAccountState, onSignIn: () -> Unit, onWifi: () -> Unit) {
    PageLayout(
        Icons.Outlined.AccountCircle,
        "Sign in to Google",
        "Use your Google Account to get apps from Google Play and to sync contacts, calendars and more. This step is optional.",
    ) {
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(bottom = 16.dp)) {
            if (state.network == NetworkStatus.OFFLINE && state.accounts.isEmpty()) {
                EmptyState(
                    Icons.Outlined.WifiOff,
                    "You're offline",
                    "Signing in to Google needs an internet connection. Connect to Wi-Fi, or tap Skip and add your account later in Settings > Accounts.",
                    action = {
                        Button(onClick = onWifi, shape = ExperienceShape.pill, modifier = Modifier.heightIn(min = 48.dp)) { Text("Connect to Wi-Fi") }
                    },
                )
            } else {
                if (state.network == NetworkStatus.NO_INTERNET) {
                    SectionHeader("Network")
                    GroupedRow(
                        "No internet access", 0, 1,
                        summary = "This network isn't reaching the internet, so signing in may not work. Tap to choose another network.",
                        icon = Icons.Outlined.Wifi,
                        onClick = onWifi,
                    )
                }
                SectionHeader("Google Account")
                val rows = state.accounts.size + 1
                state.accounts.forEachIndexed { i, account ->
                    GroupedRow(account, i, rows, summary = "Signed in", icon = Icons.Outlined.CheckCircle)
                }
                val busy = state.signIn == GoogleSignIn.InProgress
                val offline = state.network == NetworkStatus.OFFLINE
                GroupedRow(
                    if (state.accounts.isEmpty()) "Sign in" else "Add another Google Account",
                    rows - 1, rows,
                    summary = when {
                        busy -> "Continue on Google's sign-in screen"
                        offline -> "Connect to the internet to add another account"
                        else -> "Opens Google's sign-in screen"
                    },
                    icon = Icons.Outlined.PersonAdd,
                    onClick = if (busy || offline) null else onSignIn,
                    trailing = if (busy) ({ CircularProgressIndicator(Modifier.size(24.dp), strokeWidth = 2.dp) }) else null,
                )
                val status = when (val s = state.signIn) {
                    GoogleSignIn.Cancelled -> "Sign-in was cancelled. Try again, or tap Skip to do it later."
                    is GoogleSignIn.Failed -> "Couldn't sign in: ${s.reason}. Try again, or tap Skip to do it later."
                    else -> null
                }
                if (status != null) {
                    Spacer(Modifier.height(8.dp))
                    Text(
                        status,
                        style = MaterialTheme.typography.bodyMedium,
                        color = if (state.signIn is GoogleSignIn.Failed) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.padding(horizontal = 16.dp).semantics { liveRegion = LiveRegionMode.Polite },
                    )
                }
            }
            Spacer(Modifier.height(8.dp))
            Text(
                "You enter your password on Google's own sign-in screen, never in Experience Setup. " +
                    "You can add or remove accounts later in Settings > Accounts.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(horizontal = 16.dp),
            )
        }
    }
}

private tailrec fun Context.findActivity(): Activity? = when (this) {
    is Activity -> this
    is ContextWrapper -> baseContext.findActivity()
    else -> null
}
