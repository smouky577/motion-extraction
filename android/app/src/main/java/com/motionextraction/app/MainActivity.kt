package com.motionextraction.app

import android.Manifest
import android.os.SystemClock
import androidx.activity.compose.BackHandler
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.TextButton
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.LocalTextStyle
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Slider
import androidx.compose.material3.Text
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import kotlinx.coroutines.delay
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import android.content.Intent
import android.net.Uri
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.geometry.Offset
import androidx.compose.foundation.Canvas
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.FilterQuality
import androidx.compose.ui.draw.clip
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.layout.layout
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalLifecycleOwner
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import kotlin.math.roundToInt

private val Bg = Color(0xFF10120F)
private val Panel = Color(0xFF242824)
private val Accent = Color(0xFFD6F25C)
private val Ink = Color(0xFF16180F)
private val Muted = Color(0xFF9AA194)
private val Warm = Color(0xFFFFB03A)
private val Record = Color(0xFFFF4D3A)

private fun swapLabel(key: String): String = when (key) {
    "none" -> tr("Оригинал", "Original")
    "rb" -> tr("Червено ↔ синьо", "Red ↔ blue")
    "rg" -> tr("Червено ↔ зелено", "Red ↔ green")
    "gb" -> tr("Зелено ↔ синьо", "Green ↔ blue")
    "cycle_fwd" -> tr("Цикъл напред", "Cycle forward")
    "cycle_back" -> tr("Цикъл назад", "Cycle back")
    else -> key
}

private fun iirLabel(key: String): String = when (key) {
    "gray" -> tr("Сиво ±", "Signed gray")
    "abs" -> tr("Черно", "Black")
    "mask" -> tr("Маска", "Mask")
    "add" -> tr("Добавяне", "Add")
    "glow" -> tr("Сияние", "Glow")
    "color" -> tr("± цвят", "± color")
    "frozen" -> tr("Замразен", "Frozen")
    else -> key
}

private val swaps = listOf(
    "none" to "Оригинал",
    "rb" to "Червено ↔ синьо",
    "rg" to "Червено ↔ зелено",
    "gb" to "Зелено ↔ синьо",
    "cycle_fwd" to "Цикъл напред",
    "cycle_back" to "Цикъл назад",
)

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            MaterialTheme(colorScheme = darkColorScheme(background = Bg, primary = Accent)) {
                MotionScreen()
            }
        }
    }
}

@Composable
private fun MotionScreen() {
    val context = LocalContext.current
    val runtime = remember {
        MotionRuntime(context.applicationContext).also { it.updateEffects(IirSettings()) }
    }
    var fx by remember { mutableStateOf(IirSettings()) }
    var modeOpen by remember { mutableStateOf(false) }
    var preset by remember { mutableStateOf<String?>(null) }
    var showTripod by remember { mutableStateOf(false) }
    fun pushFx(next: IirSettings, reset: Boolean = false) {
        fx = next
        runtime.updateEffects(next, reset)
    }
    LaunchedEffect(runtime.mode, fx.enabled) {
        if (fx.enabled && runtime.mode == "live") {
            showTripod = true
            delay(2500)
            showTripod = false
        } else {
            showTripod = false
        }
    }
    DisposableEffect(runtime) {
        onDispose { runtime.release() }
    }
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    DisposableEffect(lifecycle, runtime) {
        val observer = LifecycleEventObserver { _, event ->
            if (event == Lifecycle.Event.ON_STOP) runtime.pause()
        }
        lifecycle.addObserver(observer)
        onDispose { lifecycle.removeObserver(observer) }
    }
    val openVideo = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri ->
        if (uri != null) runtime.openVideo(uri)
    }
    val requestCamera = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted) runtime.openCamera()
    }
    val requestMic = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) {
        runtime.toggleRecord()
    }
    var afterStorage by remember { mutableStateOf<(() -> Unit)?>(null) }
    val requestStorage = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        val action = afterStorage
        afterStorage = null
        if (granted) {
            action?.invoke()
        } else {
            Toast.makeText(
                context,
                tr("Без разрешение не мога да запазя файла", "Cannot save the file without permission"),
                Toast.LENGTH_SHORT,
            ).show()
        }
    }
    // Android 8 and 9 ask before saving to Movies and Pictures. Newer versions do not need it.
    fun withStorage(action: () -> Unit) {
        if (Build.VERSION.SDK_INT >= 29 ||
            ContextCompat.checkSelfPermission(context, Manifest.permission.WRITE_EXTERNAL_STORAGE) ==
            PackageManager.PERMISSION_GRANTED
        ) {
            action()
        } else {
            afterStorage = action
            requestStorage.launch(Manifest.permission.WRITE_EXTERNAL_STORAGE)
        }
    }
    val startRecord: () -> Unit = {
        if (runtime.mode == "live" && !runtime.recording &&
            ContextCompat.checkSelfPermission(context, Manifest.permission.RECORD_AUDIO) !=
            PackageManager.PERMISSION_GRANTED
        ) {
            requestMic.launch(Manifest.permission.RECORD_AUDIO)
        } else {
            runtime.toggleRecord()
        }
    }
    val onRecord: () -> Unit = { if (runtime.recording) runtime.toggleRecord() else withStorage(startRecord) }
    var channels by remember { mutableStateOf(false) }
    var about by remember { mutableStateOf(false) }
    var colorsOpen by remember { mutableStateOf(false) }
    var delay by remember { mutableIntStateOf(1) }
    var blur by remember { mutableIntStateOf(0) }
    var glow by remember { mutableStateOf(false) }
    var swap by remember { mutableStateOf("none") }
    var offR by remember { mutableIntStateOf(0) }
    var offG by remember { mutableIntStateOf(0) }
    var offB by remember { mutableIntStateOf(0) }
    val span = runtime.span
    fun push(
        nextDelay: Int = delay,
        nextBlur: Int = blur,
        nextGlow: Boolean = glow,
        nextSwap: String = swap,
        nextR: Int = offR,
        nextG: Int = offG,
        nextB: Int = offB,
    ) {
        runtime.settings = MotionSettings(nextDelay, nextR, nextG, nextB, nextBlur, nextGlow, nextSwap, span)
    }
    val scroll = rememberScrollState()
    var full by remember { mutableStateOf(false) }
    var recordSeconds by remember { mutableIntStateOf(0) }
    val canRecord = (runtime.mode == "live" || runtime.mode == "demo") && !runtime.exporting
    LaunchedEffect(runtime.recording) {
        recordSeconds = 0
        if (runtime.recording) {
            val start = SystemClock.elapsedRealtime()
            while (true) {
                recordSeconds = ((SystemClock.elapsedRealtime() - start) / 1000).toInt()
                kotlinx.coroutines.delay(250)
            }
        }
    }
    BackHandler(enabled = full) { full = false }
    var qrBig by remember { mutableStateOf(false) }
    var newVersion by remember { mutableStateOf<NewVersion?>(null) }
    LaunchedEffect(Unit) {
        newVersion = withContext(Dispatchers.IO) { findNewVersion(context.applicationContext) }
    }
    BackHandler(enabled = qrBig) { qrBig = false }
    val helpQr = remember(appEnglish) { helpQrBitmap(if (appEnglish) HELP_EN else HELP_BG, 4).asImageBitmap() }
    var controlsHeight by remember { mutableIntStateOf(0) }
    val density = LocalDensity.current

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(Bg),
    ) {
        if (!full) {
            Column(modifier = Modifier.padding(start = 16.dp, top = 4.dp, end = 16.dp, bottom = 4.dp)) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        "Motion Extraction",
                        color = Accent,
                        fontWeight = FontWeight.Bold,
                        fontSize = 18.sp,
                        maxLines = 1,
                        softWrap = false,
                        modifier = Modifier.padding(end = 12.dp),
                    )
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        LanguageFlag()
                        Text(
                            "by Dr. Baysinger",
                            color = Muted,
                            fontSize = 11.sp,
                            maxLines = 1,
                            modifier = Modifier
                                .padding(start = 6.dp)
                                .clickable { about = true },
                        )
                    }
                }
                Text(
                    tr("инверсия   ·   50%   ·   изместване във времето", "invert   ·   50%   ·   shift in time"),
                    color = Muted,
                    fontSize = 12.sp,
                    lineHeight = 16.sp,
                )
            }
        }
        val frame = runtime.bitmap
        Box(
            modifier = Modifier
                .fillMaxWidth()
                .weight(1f)
                .background(Color.Black),
            contentAlignment = Alignment.Center,
        ) {
            if (frame != null) {
                Image(
                    bitmap = frame.asImageBitmap(),
                    contentDescription = "Движение",
                    modifier = Modifier.fillMaxSize(),
                    contentScale = ContentScale.Crop,
                )
            } else {
                Text(
                    tr("Отвори клип, камера или демо\nНеподвижното става сиво", "Open a clip, the camera, or the demo\nStill areas turn gray"),
                    color = Muted,
                )
            }
            if (frame == null && !qrBig) {
                Image(
                    bitmap = helpQr,
                    contentDescription = tr("QR с обяснение", "Help QR"),
                    filterQuality = FilterQuality.None,
                    modifier = Modifier
                        .align(Alignment.BottomEnd)
                        .padding(10.dp)
                        .size(56.dp)
                        .clip(RoundedCornerShape(6.dp))
                        .clickable { qrBig = true },
                )
            }
            val update = newVersion
            if (frame == null && !qrBig && update != null) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    modifier = Modifier
                        .align(Alignment.BottomStart)
                        .padding(10.dp)
                        .clip(RoundedCornerShape(6.dp))
                        .clickable {
                            try {
                                context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(update.url)))
                            } catch (_: Exception) {
                            }
                        },
                ) {
                    UpdateArrow(
                        modifier = Modifier
                            .size(40.dp)
                            .background(Color(0x55000000), RoundedCornerShape(8.dp))
                            .padding(9.dp),
                    )
                    Text(
                        update.name,
                        color = Color.White.copy(alpha = 0.85f),
                        fontSize = 14.sp,
                        modifier = Modifier.padding(start = 8.dp, end = 4.dp),
                    )
                }
            }
            if (frame == null && qrBig) {
                Column(
                    modifier = Modifier
                        .fillMaxSize()
                        .background(Color.Black)
                        .clickable { qrBig = false }
                        .padding(12.dp),
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.Center,
                ) {
                    Image(
                        bitmap = helpQr,
                        contentDescription = tr("QR с обяснение", "Help QR"),
                        filterQuality = FilterQuality.None,
                        modifier = Modifier
                            .weight(1f, fill = false)
                            .aspectRatio(1f)
                            .clickable {
                                withStorage {
                                    val ok = saveHelpQr(context, appEnglish)
                                    Toast.makeText(
                                        context,
                                        if (ok) tr("Запазено в Pictures/Motion Extraction", "Saved to Pictures/Motion Extraction")
                                        else tr("Не можах да запазя снимката", "Could not save the picture"),
                                        Toast.LENGTH_SHORT,
                                    ).show()
                                    qrBig = false
                                }
                            },
                    )
                    Text(
                        tr("Цъкни още веднъж за снимка", "Tap again to save a picture"),
                        color = Color.White,
                        fontSize = 14.sp,
                        modifier = Modifier.padding(top = 10.dp),
                    )
                }
            }
            if (frame != null) {
                FullScreenIcon(
                    exit = full,
                    modifier = Modifier
                        .align(Alignment.BottomEnd)
                        .padding(10.dp)
                        .size(40.dp)
                        .background(Color(0x55000000), RoundedCornerShape(8.dp))
                        .clickable { full = !full }
                        .padding(9.dp),
                )
            }
            if (showTripod) {
                Text(
                    tr("Ползвай статив", "Use a tripod"),
                    color = Color.White,
                    fontSize = 13.sp,
                    modifier = Modifier
                        .align(Alignment.BottomCenter)
                        .padding(bottom = 8.dp)
                        .background(Color(0xAA10120F), RoundedCornerShape(6.dp))
                        .padding(horizontal = 10.dp, vertical = 4.dp),
                )
            }
        }
        if (full) {
            ActionButton(
                if (runtime.recording) "●  " + recordClock(recordSeconds) + "   " + tr("Спри записа", "Stop rec") else tr("Запис", "Record"),
                if (runtime.recording) Record else Panel,
                Color.White,
                canRecord,
                Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 16.dp, vertical = 10.dp),
            ) { onRecord() }
        } else Column(
            modifier = Modifier
                .fillMaxWidth()
                .then(
                    if (channels && controlsHeight > 0) {
                        Modifier.height(with(density) { controlsHeight.toDp() })
                    } else if (fx.enabled) {
                        val locked = if (controlsHeight > 0) with(density) { controlsHeight.toDp() } else 320.dp
                        Modifier.height(locked)
                    } else {
                        Modifier
                    }
                )
                .onSizeChanged { size ->
                    if (!channels && !fx.enabled) controlsHeight = size.height
                }
                .then(if (channels) Modifier else Modifier.verticalScroll(scroll))
                .padding(start = 16.dp, top = 8.dp, end = 16.dp, bottom = if (channels || fx.enabled) 8.dp else 14.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
        if (!channels && runtime.mode == "file" && runtime.position >= 0f) {
            Slider(
                value = runtime.position.coerceIn(0f, 1f),
                onValueChange = { runtime.seek(it) },
            )
        }
        if (!channels) Column(
            modifier = Modifier.fillMaxWidth(),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                ActionButton(
                    tr("Отвори", "Open"),
                    if (runtime.mode == "idle") Accent else Panel,
                    if (runtime.mode == "idle") Ink else Color.White,
                    runtime.exporting.not(),
                    Modifier.weight(1f),
                ) { openVideo.launch("video/*") }
                ActionButton(
                    tr("Камера", "Camera"),
                    if (runtime.mode == "live") Accent else Panel,
                    if (runtime.mode == "live") Ink else Color.White,
                    !runtime.exporting,
                    Modifier.weight(1f),
                ) {
                    if (runtime.mode == "live") {
                        runtime.stop()
                    } else if (
                        ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) ==
                        PackageManager.PERMISSION_GRANTED
                    ) {
                        runtime.openCamera()
                    } else {
                        requestCamera.launch(Manifest.permission.CAMERA)
                    }
                }
                ActionButton(
                    if (runtime.recording) tr("Спри ", "Stop ") + recordClock(recordSeconds) else tr("Запис", "Record"),
                    if (runtime.recording) Record else Panel,
                    Color.White,
                    canRecord,
                    Modifier.weight(1f),
                ) { onRecord() }
            }
            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                ActionButton(
                    if (runtime.playing && runtime.mode == "file") tr("Пауза", "Pause") else tr("Пусни", "Play"),
                    if (runtime.mode == "file") Accent else Panel,
                    if (runtime.mode == "file") Ink else Color.White,
                    runtime.mode == "file" && !runtime.exporting,
                    Modifier.weight(1f),
                ) { runtime.togglePlay() }
                ActionButton(
                    tr("Експорт", "Export"),
                    Panel,
                    Color.White,
                    runtime.mode == "file" && !runtime.exporting && !runtime.recording,
                    Modifier.weight(1f),
                ) {
                    withStorage { runtime.export() }
                }
                ActionButton(
                    tr("Демо", "Demo"),
                    if (runtime.mode == "demo") Accent else Panel,
                    if (runtime.mode == "demo") Ink else Color.White,
                    !runtime.exporting,
                    Modifier.weight(1f),
                ) {
                    if (runtime.mode == "demo") runtime.stop() else runtime.openDemo()
                }
            }
        }
        if (!channels && !fx.enabled) LabeledSlider(
            title = tr("Изместване", "Delay"),
            value = delay.toFloat(),
            range = 1f..span.toFloat(),
            steps = (span - 2).coerceAtLeast(0),
            caption = frameCaption(delay, span),
        ) {
            delay = it.roundToInt().coerceIn(1, span)
            push(nextDelay = delay)
        }
        if (!channels && !fx.enabled) LabeledSlider(
            title = tr("Блур за детайл", "Detail blur"),
            value = blur.toFloat(),
            range = 0f..24f,
            steps = 23,
            caption = if (blur <= 0) tr("дребен детайл", "fine detail") else tr("блур $blur  ·  по-едър", "blur $blur  ·  coarser"),
        ) {
            blur = it.roundToInt().coerceIn(0, 24)
            push(nextBlur = blur)
        }
        if (!channels) Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            ActionButton(
                tr("Изместване", "Delay"),
                if (!fx.enabled) Accent else Panel,
                if (!fx.enabled) Ink else Color.White,
                true,
                Modifier.weight(1f),
            ) {
                channels = false
                pushFx(fx.copy(enabled = false))
            }
            ActionButton(
                tr("Ефекти", "Effects"),
                if (fx.enabled) Accent else Panel,
                if (fx.enabled) Ink else Color.White,
                true,
                Modifier.weight(1f),
            ) {
                channels = false
                if (fx.enabled) pushFx(fx.copy(enabled = false)) else pushFx(fx.copy(enabled = true), reset = true)
            }
        }
        if (!channels && fx.enabled) {
            EffectsPanel(
                fx = fx,
                modeOpen = modeOpen,
                onModeOpen = { modeOpen = it },
                onChange = { pushFx(it) },
                preset = preset,
                onPreset = { key, next ->
                    preset = key
                    pushFx(next, reset = true)
                },
                onFreeze = { runtime.freezeReference() },
                onReset = {
                    preset = null
                    pushFx(IirSettings(enabled = true), reset = true)
                },
            )
        }
        if (!fx.enabled) Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            ActionButton(
                if (glow) tr("Сияние ВКЛ", "Glow ON") else tr("Сияние", "Glow"),
                if (glow) Warm else Panel,
                if (glow) Ink else Color.White,
                true,
                Modifier.weight(1f),
            ) {
                glow = !glow
                push(nextGlow = glow)
            }
            Box(modifier = Modifier.weight(1f)) {
                ActionButton(tr("Цветове", "Colors"), Panel, Color.White, true, Modifier.fillMaxWidth()) { colorsOpen = true }
                DropdownMenu(expanded = colorsOpen, onDismissRequest = { colorsOpen = false }) {
                    swaps.forEach { (key, _) ->
                        DropdownMenuItem(
                            text = { Text(swapLabel(key)) },
                            onClick = {
                                swap = key
                                push(nextSwap = key)
                                colorsOpen = false
                            },
                        )
                    }
                }
            }
            ActionButton(
                tr("Канали", "Channels"),
                if (channels) Accent else Panel,
                if (channels) Ink else Color.White,
                true,
                Modifier.weight(1f),
            ) { channels = !channels }
        }
        if (channels) {
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .weight(1f),
                verticalArrangement = Arrangement.SpaceBetween,
            ) {
                ChannelSlider(tr("Червено", "Red"), Color(0xFFE25B4A), offR, delay, span) {
                    offR = it
                    push(nextR = it)
                }
                ChannelSlider(tr("Зелено", "Green"), Color(0xFF8DCE78), offG, delay, span) {
                    offG = it
                    push(nextG = it)
                }
                ChannelSlider(tr("Синьо", "Blue"), Color(0xFF7EB0E8), offB, delay, span) {
                    offB = it
                    push(nextB = it)
                }
            }
        }
        }
        if (about) {
            AboutDialog { about = false }
        }
    }
}

@Composable
private fun EffectsPanel(
    fx: IirSettings,
    modeOpen: Boolean,
    onModeOpen: (Boolean) -> Unit,
    onChange: (IirSettings) -> Unit,
    preset: String?,
    onPreset: (String, IirSettings) -> Unit,
    onFreeze: () -> Unit,
    onReset: () -> Unit,
) {
    val modeLabel = iirLabel(fx.mode)
    Column(
        modifier = Modifier.fillMaxWidth(),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            ActionButton(tr("Капки", "Drops"), Panel, presetColor(preset, "insects"), true, Modifier.weight(1f)) { onPreset("insects", fx.insects()) }
            ActionButton(tr("Трева", "Grass"), Panel, presetColor(preset, "grass"), true, Modifier.weight(1f)) { onPreset("grass", fx.grass()) }
        }
        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            ActionButton(tr("Пара", "Vapor"), Panel, presetColor(preset, "vapor"), true, Modifier.weight(1f)) { onPreset("vapor", fx.vapor()) }
            ActionButton(tr("Луна", "Moon"), Panel, presetColor(preset, "moon"), true, Modifier.weight(1f)) { onPreset("moon", fx.moon()) }
        }
        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Box(modifier = Modifier.weight(1f)) {
                ActionButton(modeLabel, Accent, Ink, true, Modifier.fillMaxWidth()) { onModeOpen(true) }
                DropdownMenu(expanded = modeOpen, onDismissRequest = { onModeOpen(false) }) {
                    iirModes.forEach { (key, _) ->
                        DropdownMenuItem(
                            text = { Text(iirLabel(key)) },
                            onClick = {
                                onChange(fx.copy(mode = key))
                                onModeOpen(false)
                            },
                        )
                    }
                }
            }
            ActionButton(
                if (fx.white) tr("Бяло", "White") else tr("По канали", "Per channel"),
                if (fx.white) Warm else Panel,
                if (fx.white) Ink else Color.White,
                true,
                Modifier.weight(1f),
            ) { onChange(fx.copy(white = !fx.white)) }
        }
        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            ActionButton(
                if (fx.lockExposure) tr("AE заключен", "AE locked") else tr("Заключи AE", "Lock AE"),
                if (fx.lockExposure) Warm else Panel,
                if (fx.lockExposure) Ink else Color.White,
                true,
                Modifier.weight(1f),
            ) { onChange(fx.copy(lockExposure = !fx.lockExposure)) }
            ActionButton(
                tr("Замрази сега", "Freeze now"),
                Panel,
                Color.White,
                fx.mode == "frozen",
                Modifier.weight(1f),
            ) { onFreeze() }
        }
        LabeledSlider(tr("Памет", "Memory"), fx.memory, 0.1f..10f, 0, "%.1f %s".format(fx.memory, tr("сек", "sec"))) {
            onChange(fx.copy(memory = it.coerceIn(0.1f, 10f)))
        }
        LabeledSlider(tr("Изглаждане", "Smoothing"), fx.aFast, 0.1f..0.6f, 0, "a %.2f".format(fx.aFast)) {
            onChange(fx.copy(aFast = it.coerceIn(0.1f, 0.6f)))
        }
        LabeledSlider(tr("Усилване", "Gain"), fx.gain, 1f..12f, 0, "×%.1f".format(fx.gain)) {
            onChange(fx.copy(gain = it.coerceIn(1f, 12f)))
        }
        LabeledSlider(tr("Праг", "Threshold"), fx.thr, 0f..10f, 0, "%.1f".format(fx.thr)) {
            onChange(fx.copy(thr = it.coerceIn(0f, 10f)))
        }
        LabeledSlider(tr("Гама", "Gamma"), fx.gamma, 0.4f..1f, 0, "%.2f".format(fx.gamma)) {
            onChange(fx.copy(gamma = it.coerceIn(0.4f, 1f)))
        }
        LabeledSlider(tr("Блур", "Blur"), fx.blur, 0f..8f, 0, if (fx.blur < 0.2f) tr("без", "none") else "%.1f".format(fx.blur)) {
            onChange(fx.copy(blur = it.coerceIn(0f, 8f)))
        }
        LabeledSlider(tr("Оригинал", "Original"), fx.dim, 0f..1f, 0, "%.2f".format(fx.dim)) {
            onChange(fx.copy(dim = it.coerceIn(0f, 1f)))
        }
        LabeledSlider(tr("Ореол", "Halo"), fx.glowSigma, 4f..30f, 0, "%.0f".format(fx.glowSigma)) {
            onChange(fx.copy(glowSigma = it.coerceIn(4f, 30f)))
        }
        LabeledSlider(tr("Сила на ореола", "Halo strength"), fx.glowStrength, 0f..2f, 0, "%.2f".format(fx.glowStrength)) {
            onChange(fx.copy(glowStrength = it.coerceIn(0f, 2f)))
        }
        LabeledSlider(
            tr("Обновяване", "Refresh"),
            fx.refreshSec,
            0f..60f,
            0,
            if (fx.refreshSec < 0.5f) tr("никога", "never") else "%.0f %s".format(fx.refreshSec, tr("сек", "sec")),
        ) {
            onChange(fx.copy(refreshSec = it.coerceIn(0f, 60f)))
        }
        LabeledSlider(tr("Мащаб", "Scale"), fx.scale, 0.25f..1f, 0, "%.2f".format(fx.scale)) {
            onChange(fx.copy(scale = it.coerceIn(0.25f, 1f)))
        }
        ActionButton(tr("Нулирай", "Reset"), Panel, Color.White, true, Modifier.fillMaxWidth()) { onReset() }
    }
}

@Composable
private fun ActionButton(
    text: String,
    background: Color,
    foreground: Color,
    enabled: Boolean,
    modifier: Modifier = Modifier,
    onClick: () -> Unit,
) {
    Button(
        onClick = onClick,
        enabled = enabled,
        modifier = modifier.height(30.dp),
        contentPadding = PaddingValues(horizontal = 8.dp, vertical = 0.dp),
        colors = ButtonDefaults.buttonColors(
            containerColor = background,
            contentColor = foreground,
            disabledContainerColor = Panel,
            disabledContentColor = Muted,
        ),
        shape = RoundedCornerShape(6.dp),
    ) {
        Text(text, fontSize = 13.sp, maxLines = 1, textAlign = TextAlign.Center)
    }
}

@Composable
private fun LabeledSlider(
    title: String,
    value: Float,
    range: ClosedFloatingPointRange<Float>,
    steps: Int,
    caption: String,
    onChange: (Float) -> Unit,
) {
    Column(modifier = Modifier.fillMaxWidth()) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(title, color = Muted)
            Text(caption, color = Color.White, fontSize = 13.sp, textAlign = TextAlign.End)
        }
        Slider(
            value = value.coerceIn(range.start, range.endInclusive),
            onValueChange = onChange,
            valueRange = range,
            steps = steps,
            modifier = Modifier
                .padding(horizontal = sliderSideInset())
                .pullUp(10.dp),
        )
    }
}

@Composable
private fun ChannelSlider(name: String, color: Color, value: Int, delay: Int, span: Int, onChange: (Int) -> Unit) {
    val total = (delay + value).coerceIn(0, span * 2)
    Text("$name    ${value.signed()}    ${tr("общо", "total")} $total ${tr("к", "f")}", color = color, fontSize = 13.sp)
    Slider(
        value = value.toFloat(),
        onValueChange = { onChange(it.roundToInt().coerceIn(-span, span)) },
        valueRange = -span.toFloat()..span.toFloat(),
        steps = (span * 2 - 1).coerceAtLeast(0),
        modifier = Modifier.padding(horizontal = sliderSideInset()),
    )
}

@Composable
private fun sliderSideInset(): Dp {
    val prefix = rememberTextMeasurer().measure(text = "Из", style = LocalTextStyle.current).size.width
    return with(LocalDensity.current) { prefix.toDp() }
}

private fun frameCaption(delay: Int, span: Int): String {
    val seconds = delay.toFloat() / span.coerceAtLeast(1)
    val word = if (delay == 1) tr("кадър", "frame") else tr("кадъра", "frames")
    return "$delay $word   ·   ${"%.2f".format(seconds)} ${tr("сек", "sec")}"
}

@Composable
private fun FullScreenIcon(exit: Boolean, modifier: Modifier = Modifier) {
    Canvas(modifier = modifier) {
        val w = size.width
        val h = size.height
        val arm = w * 0.32f
        val stroke = Stroke(width = w * 0.11f, cap = StrokeCap.Round, join = StrokeJoin.Round)
        val color = Color.White.copy(alpha = 0.85f)
        listOf(Offset(0f, 0f), Offset(w, 0f), Offset(0f, h), Offset(w, h)).forEach { corner ->
            val dx = if (corner.x == 0f) 1f else -1f
            val dy = if (corner.y == 0f) 1f else -1f
            val tip = if (exit) Offset(corner.x + dx * arm, corner.y + dy * arm) else corner
            val out = if (exit) -1f else 1f
            val path = Path().apply {
                moveTo(tip.x + out * dx * arm, tip.y)
                lineTo(tip.x, tip.y)
                lineTo(tip.x, tip.y + out * dy * arm)
            }
            drawPath(path, color, style = stroke)
        }
    }
}

@Composable
private fun UpdateArrow(modifier: Modifier = Modifier) {
    Canvas(modifier = modifier) {
        val w = size.width
        val h = size.height
        val stroke = Stroke(width = w * 0.11f, cap = StrokeCap.Round, join = StrokeJoin.Round)
        val path = Path().apply {
            moveTo(w * 0.2f, h * 0.42f)
            lineTo(w * 0.5f, h * 0.12f)
            lineTo(w * 0.8f, h * 0.42f)
            moveTo(w * 0.5f, h * 0.14f)
            lineTo(w * 0.5f, h * 0.88f)
        }
        drawPath(path, Color.White.copy(alpha = 0.85f), style = stroke)
    }
}

private fun presetColor(selected: String?, key: String): Color = if (selected == key) Accent else Color.White

private fun recordClock(seconds: Int): String = "%d:%02d".format(seconds / 60, seconds % 60)

private fun Int.signed(): String = if (this > 0) "+$this" else toString()

private const val ABOUT_EN = "Donate to Dr. Baysinger. He promises to spend it on hookers and beer."
private const val ABOUT_BG = "Дарете на Dr. Baysinger. Той обещава да ги изхарчи за курви и бело."
private const val REVOLUT = "revolut.me/georgi09qc"
private val BTC = listOf(
    "bc1qr84akpfry7sjs6759wwq722fyert9apcarpst6",
    "bc1p6hp5q20u9t9upsjt7425wgqdrs0cr8wnnlf9atu24z92pzsnq85q62uc8e",
)

@Composable
private fun AboutDialog(onClose: () -> Unit) {
    val context = LocalContext.current
    AlertDialog(
        onDismissRequest = onClose,
        containerColor = Panel,
        titleContentColor = Color.White,
        textContentColor = Color.White,
        confirmButton = {
            TextButton(onClick = onClose) { Text("OK", color = Accent) }
        },
        title = { Text("About", fontWeight = FontWeight.Bold) },
        text = {
            Column(
                modifier = Modifier
                    .heightIn(max = 420.dp)
                    .verticalScroll(rememberScrollState()),
            ) {
                Text(ABOUT_EN)
                Text(ABOUT_BG, modifier = Modifier.padding(top = 12.dp))
                Text("Revolut", fontWeight = FontWeight.Bold, modifier = Modifier.padding(top = 20.dp))
                CopyLine(REVOLUT, context)
                Text("BTC address", fontWeight = FontWeight.Bold, modifier = Modifier.padding(top = 16.dp))
                BTC.forEach { CopyLine(it, context) }
            }
        },
    )
}

@Composable
private fun CopyLine(value: String, context: Context) {
    Text(
        value,
        color = Accent,
        modifier = Modifier
            .fillMaxWidth()
            .clickable {
                val clipboard = context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
                clipboard.setPrimaryClip(ClipData.newPlainText("address", value))
                Toast.makeText(context, "Copied", Toast.LENGTH_SHORT).show()
            }
            .padding(vertical = 6.dp),
    )
}

private fun Modifier.pullUp(by: Dp): Modifier = layout { measurable, constraints ->
    val placeable = measurable.measure(constraints)
    val lift = by.roundToPx().coerceAtMost(placeable.height)
    layout(placeable.width, placeable.height - lift) {
        placeable.place(0, -lift)
    }
}
