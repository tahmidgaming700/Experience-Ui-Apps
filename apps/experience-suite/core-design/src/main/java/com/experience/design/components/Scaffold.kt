package com.experience.design.components

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.widthIn
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.CenterAlignedTopAppBar
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LargeTopAppBar
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.nestedscroll.nestedScroll
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.experience.design.theme.AmbientBackdrop
import com.experience.design.tv.LocalIsTv
import com.experience.design.tv.tvSafeArea

/**
 * Standard EarthOS screen in the One UI manner: a tall header that places the title
 * low on the screen within thumb reach, collapsing into a translucent glass bar as the
 * content scrolls; an ambient backdrop beneath glass cards; content constrained to a
 * readable width on tablets.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ExperienceScaffold(
    title: String,
    modifier: Modifier = Modifier,
    onBack: (() -> Unit)? = null,
    actions: @Composable RowScope.() -> Unit = {},
    floatingActionButton: @Composable () -> Unit = {},
    bottomBar: @Composable () -> Unit = {},
    snackbarHostState: SnackbarHostState = remember { SnackbarHostState() },
    maxContentWidth: androidx.compose.ui.unit.Dp = 840.dp,
    /** Updater-scoped: a compact, centered HarmonyOS-style top bar (not the tall One UI header). */
    centered: Boolean = false,
    /** Updater-scoped: request a single near-black backdrop instead of the ambient blooms. */
    flatBackdrop: Boolean = false,
    content: @Composable (PaddingValues) -> Unit,
) {
    val scrollBehavior = TopAppBarDefaults.exitUntilCollapsedScrollBehavior()
    // TV: a 540dp-tall canvas, so a shorter header, and overscan-safe margins.
    val tv = LocalIsTv.current
    Box(modifier.fillMaxSize()) {
        AmbientBackdrop(flat = flatBackdrop)
        Scaffold(
            // The compact centered bar needs no collapse-on-scroll behaviour.
            modifier = if (centered) Modifier.tvSafeArea() else Modifier.tvSafeArea().nestedScroll(scrollBehavior.nestedScrollConnection),
            topBar = {
                if (centered) {
                    CenterAlignedTopAppBar(
                        title = {
                            Text(
                                title,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                                // Small centred title (titleLarge ~22sp), not the One UI displaySmall header.
                                style = MaterialTheme.typography.titleLarge,
                            )
                        },
                        navigationIcon = {
                            if (onBack != null) {
                                IconButton(onClick = onBack) {
                                    Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = stringResource(android.R.string.cancel))
                                }
                            }
                        },
                        actions = actions,
                        colors = TopAppBarDefaults.centerAlignedTopAppBarColors(
                            containerColor = Color.Transparent,
                            scrolledContainerColor = Color.Transparent,
                        ),
                    )
                } else {
                    LargeTopAppBar(
                        title = {
                            Text(
                                title,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                                // Large and light in the expanded header, as in One UI.
                                style = if (tv) MaterialTheme.typography.headlineLarge else MaterialTheme.typography.displaySmall,
                            )
                        },
                        navigationIcon = {
                            if (onBack != null) {
                                IconButton(onClick = onBack) {
                                    Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = stringResource(android.R.string.cancel))
                                }
                            }
                        },
                        actions = actions,
                        scrollBehavior = scrollBehavior,
                        expandedHeight = if (tv) 112.dp else 224.dp,
                        colors = TopAppBarDefaults.largeTopAppBarColors(
                            containerColor = Color.Transparent,
                            scrolledContainerColor = MaterialTheme.colorScheme.surface.copy(alpha = 0.78f),
                        ),
                    )
                }
            },
            floatingActionButton = floatingActionButton,
            bottomBar = bottomBar,
            snackbarHost = { SnackbarHost(snackbarHostState) },
            containerColor = Color.Transparent,
            contentWindowInsets = WindowInsets.safeDrawing,
        ) { padding ->
            Box(Modifier.fillMaxSize(), contentAlignment = Alignment.TopCenter) {
                Box(Modifier.widthIn(max = maxContentWidth)) { content(padding) }
            }
        }
    }
}

/** Column content helper with standard horizontal padding. */
@Composable
fun ScreenColumn(padding: PaddingValues, content: @Composable ColumnScope.() -> Unit) {
    androidx.compose.foundation.layout.Column(
        Modifier.padding(padding).padding(horizontal = 16.dp),
        content = content,
    )
}
