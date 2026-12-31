package com.experience.updater.ui

import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.CheckCircle
import androidx.compose.material.icons.outlined.Mail
import androidx.compose.material3.Button
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.foundation.text.KeyboardOptions
import com.experience.design.components.ExperienceScaffold
import com.experience.design.components.GlassCard
import com.experience.design.components.ScreenColumn
import com.experience.design.components.SectionHeader
import com.experience.updater.logic.BetaEnroll

private data class Mcq(val question: String, val options: List<String>, val required: String? = null)

private val QUESTIONS = listOf(
    Mcq(
        "Beta builds are not boot-tested and may not start. Do you accept the risk?",
        listOf("Yes, I accept", "No"),
        required = "Yes, I accept",
    ),
    Mcq("Which device will you test on?", listOf("Huawei Y9 2019 (JKM-LX2)", "Huawei Wine", "Another device")),
    Mcq("How will you install builds?", listOf("Harmony Recovery", "TWRP", "Fastboot")),
    Mcq("Can you capture a log (logcat or the recovery log) if a build fails?", listOf("Yes", "Sometimes", "No")),
)

/**
 * The beta-enrolment flow: intro → questions → email → email the request to the developer,
 * who replies with an enrolment ID the tester types back. The app validates that ID offline
 * against [BetaEnroll.idFor]; nothing is sent automatically and there is no server.
 * [onEnrolled] gets the email and the confirmed ID.
 */
@Composable
fun BetaEnrollmentScreen(onBack: () -> Unit, onEnrolled: (email: String, id: String) -> Unit) {
    var step by rememberSaveable { mutableStateOf(0) }
    val answers = remember { mutableStateListOf<String?>(null, null, null, null) }
    var email by rememberSaveable { mutableStateOf("") }
    var entered by rememberSaveable { mutableStateOf("") }

    ExperienceScaffold(title = "Beta program", onBack = onBack) { padding ->
        Column(Modifier.verticalScroll(rememberScrollState())) {
            ScreenColumn(padding) {
                when (step) {
                    0 -> IntroStep(onNext = { step = 1 })
                    1 -> QuestionsStep(answers, onNext = { step = 2 })
                    2 -> EmailStep(email, onEmail = { email = it }, onNext = { step = 3 })
                    else -> RequestStep(
                        email, answers, entered,
                        onEntered = { entered = it },
                        onEnroll = { onEnrolled(email.trim(), BetaEnroll.idFor(email)) },
                    )
                }
                Spacer(Modifier.height(32.dp))
            }
        }
    }
}

@Composable
private fun IntroStep(onNext: () -> Unit) {
    SectionHeader("EarthOS Beta")
    GlassCard {
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("Test beta builds before they reach the stable channel.", style = MaterialTheme.typography.bodyMedium)
            Text(
                "You answer a few questions, then email a request to the developer, who replies with your " +
                    "enrolment ID. Enter it here to switch the beta channel on. There is no server.",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Text(
                "Beta builds are not boot-tested and may fail to start; be ready to re-flash a stable build.",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error,
            )
        }
    }
    Spacer(Modifier.height(16.dp))
    Button(onClick = onNext, modifier = Modifier.fillMaxWidth()) { Text("Start") }
}

@Composable
private fun QuestionsStep(answers: MutableList<String?>, onNext: () -> Unit) {
    SectionHeader("A few questions")
    QUESTIONS.forEachIndexed { qi, mcq ->
        GlassCard {
            Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                Text(mcq.question, style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold)
                mcq.options.forEach { option ->
                    Row(
                        Modifier.fillMaxWidth().selectable(selected = answers[qi] == option, onClick = { answers[qi] = option }).padding(vertical = 4.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        RadioButton(selected = answers[qi] == option, onClick = { answers[qi] = option })
                        Text(option, style = MaterialTheme.typography.bodyMedium, modifier = Modifier.padding(start = 4.dp))
                    }
                }
            }
        }
        Spacer(Modifier.height(12.dp))
    }
    val allAnswered = answers.all { it != null }
    val riskOk = answers.getOrNull(0) == QUESTIONS[0].required
    if (allAnswered && !riskOk) {
        Text("You must accept the risk to enrol in the beta.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
        Spacer(Modifier.height(8.dp))
    }
    Button(onClick = onNext, enabled = allAnswered && riskOk, modifier = Modifier.fillMaxWidth()) { Text("Next") }
}

@Composable
private fun EmailStep(email: String, onEmail: (String) -> Unit, onNext: () -> Unit) {
    SectionHeader("Your email")
    OutlinedTextField(
        value = email,
        onValueChange = onEmail,
        label = { Text("name@host.tld") },
        singleLine = true,
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Email),
        isError = email.isNotBlank() && !BetaEnroll.isValidEmail(email),
        modifier = Modifier.fillMaxWidth(),
    )
    Spacer(Modifier.height(8.dp))
    Text(
        "Your request is emailed to ${BetaEnroll.CONTACT} when you tap send. The developer replies with your " +
            "enrolment ID. Nothing is sent automatically and there is no server.",
        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
    )
    Spacer(Modifier.height(16.dp))
    Button(onClick = onNext, enabled = BetaEnroll.isValidEmail(email), modifier = Modifier.fillMaxWidth()) { Text("Next") }
}

@Composable
private fun RequestStep(
    email: String,
    answers: List<String?>,
    entered: String,
    onEntered: (String) -> Unit,
    onEnroll: () -> Unit,
) {
    val context = LocalContext.current
    SectionHeader("Request your enrolment ID")
    GlassCard {
        Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text("Email the developer; they reply with your enrolment ID.", style = MaterialTheme.typography.bodyMedium)
            Text("Request code: ${BetaEnroll.requestCode(email)}", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
    Spacer(Modifier.height(12.dp))
    Button(
        onClick = {
            val subject = "EarthOS Beta Enrollment"
            val body = buildString {
                appendLine("EarthOS Beta enrolment request")
                appendLine()
                appendLine("Email: $email")
                appendLine("Request code: ${BetaEnroll.requestCode(email)}")
                appendLine()
                appendLine("Answers:")
                QUESTIONS.forEachIndexed { i, q -> appendLine("- ${q.question} ${answers.getOrNull(i) ?: "—"}") }
            }
            val uri = Uri.parse("mailto:${Uri.encode(BetaEnroll.CONTACT)}?subject=${Uri.encode(subject)}&body=${Uri.encode(body)}")
            runCatching { context.startActivity(Intent.createChooser(Intent(Intent.ACTION_SENDTO, uri), "Send enrolment request")) }
        },
        modifier = Modifier.fillMaxWidth(),
    ) {
        Icon(Icons.Outlined.Mail, contentDescription = null, modifier = Modifier.padding(end = 8.dp))
        Text("Request enrolment ID")
    }
    Spacer(Modifier.height(20.dp))
    SectionHeader("Enter the ID the developer sent")
    OutlinedTextField(
        value = entered,
        onValueChange = onEntered,
        label = { Text("Enrolment ID (e.g. EB-XXXX-XXXX)") },
        singleLine = true,
        isError = entered.isNotBlank() && !BetaEnroll.matches(entered, email),
        modifier = Modifier.fillMaxWidth(),
    )
    Spacer(Modifier.height(16.dp))
    val ok = BetaEnroll.matches(entered, email)
    Button(onClick = onEnroll, enabled = ok, modifier = Modifier.fillMaxWidth()) {
        Icon(Icons.Outlined.CheckCircle, contentDescription = null, modifier = Modifier.padding(end = 8.dp))
        Text("Enrol in the beta")
    }
    if (entered.isNotBlank() && !ok) {
        Spacer(Modifier.height(8.dp))
        Text("That ID does not match. Check the characters (0 and O, 1 and I are not used).", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
    }
}
