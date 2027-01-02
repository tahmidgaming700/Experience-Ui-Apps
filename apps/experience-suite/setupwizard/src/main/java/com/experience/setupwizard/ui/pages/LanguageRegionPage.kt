package com.experience.setupwizard.ui.pages

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Language
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import com.experience.design.components.SectionHeader
import com.experience.design.components.SwitchRow
import com.experience.setupwizard.R
import com.experience.setupwizard.SetupViewModel
import com.experience.setupwizard.model.LocaleCatalog
import com.experience.setupwizard.ui.ChoiceRow
import com.experience.setupwizard.ui.PageLayout
import com.experience.setupwizard.ui.SearchField

/**
 * Language and region on one screen (the first real choice in EarthOS setup). Picking a
 * language narrows the region list to that language's countries; the locale is applied by
 * the view model when the user moves on.
 */
@Composable
fun LanguageRegionPage(vm: SetupViewModel) {
    val language by vm.languageTag.collectAsState()
    val region by vm.region.collectAsState()
    var query by rememberSaveable { mutableStateOf("") }
    val langItems = remember(query, language) { LocaleCatalog.filterLanguages(vm.languages, query) }
    val state = rememberLazyListState(
        initialFirstVisibleItemIndex = vm.languages.indexOfFirst { it.tag == language }.coerceAtLeast(0),
    )

    val offered = remember(language) { vm.regions() }
    var showAll by rememberSaveable(language) { mutableStateOf(offered.isEmpty()) }
    val regionItems = remember(language, showAll) { if (showAll) LocaleCatalog.allRegions(language) else offered }

    PageLayout(Icons.Outlined.Language, stringResource(R.string.language_title), stringResource(R.string.language_desc)) {
        Column(Modifier.fillMaxSize()) {
            SearchField(query, { query = it }, stringResource(R.string.search_languages))
            LazyColumn(state = state, contentPadding = PaddingValues(bottom = 24.dp)) {
                itemsIndexed(langItems, key = { _, it -> "lang_${it.tag}" }) { i, lang ->
                    ChoiceRow(
                        title = lang.nativeName,
                        summary = lang.localizedName.takeIf { it != lang.nativeName },
                        selected = lang.tag == language,
                        index = i, count = langItems.size,
                    ) { vm.selectLanguage(lang.tag) }
                }
                if (regionItems.isNotEmpty()) {
                    item(key = "region_header") { SectionHeader(stringResource(R.string.region_section)) }
                    if (offered.isNotEmpty()) {
                        item(key = "region_showall") { SwitchRow(stringResource(R.string.show_all_regions), showAll, { showAll = it }, 0, 1) }
                    }
                    itemsIndexed(regionItems, key = { _, it -> "region_${it.country}" }) { i, r ->
                        ChoiceRow(r.name, r.country == region, i, regionItems.size) { vm.selectRegion(r.country) }
                    }
                }
            }
        }
    }
}
