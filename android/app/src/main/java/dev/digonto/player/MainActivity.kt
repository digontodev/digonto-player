package dev.digonto.player

import android.Manifest
import android.content.ComponentName
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Build
import android.os.Bundle
import android.view.Gravity
import android.view.View
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import androidx.lifecycle.lifecycleScope
import androidx.media3.common.MediaItem
import androidx.media3.common.Player
import androidx.media3.session.MediaController
import androidx.media3.session.SessionToken
import com.google.common.util.concurrent.MoreExecutors
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** your music and videos; music goes on in the background with controls in the notification */
class MainActivity : AppCompatActivity() {

    private lateinit var tabs: LinearLayout
    private lateinit var list: LinearLayout
    private lateinit var mini: LinearLayout
    private lateinit var miniTitle: TextView
    private lateinit var miniPlay: TextView
    private var showVideos = false
    private var controller: MediaController? = null
    private var music: List<Media> = emptyList()
    private var videos: List<Media> = emptyList()
    private var pending: (() -> Unit)? = null

    private val ask = registerForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { load() }

    private val openFile = registerForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri == null) return@registerForActivityResult
        val type = contentResolver.getType(uri) ?: ""
        if (type.startsWith("video/")) startActivity(Intent(this, VideoActivity::class.java).setData(uri).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION))
        else playItems(listOf(MediaItem.fromUri(uri)), 0)
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val root = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setBackgroundColor(Dg.PAPER) }
        val bar = header(tr("Digonto Player"), "Your music and videos - offline", null)
        headerAction(bar, tr("Open")) { openFile.launch(arrayOf("audio/*", "video/*")) }
        root.addView(bar)
        tabs = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; setPadding(dp(16), dp(12), dp(16), dp(6)) }
        root.addView(tabs)
        val scroll = ScrollView(this)
        list = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(dp(16), dp(4), dp(16), dp(16)) }
        scroll.addView(list)
        root.addView(scroll, LinearLayout.LayoutParams(MATCH, 0, 1f))

        mini = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(16), dp(10), dp(10), dp(10))
            background = GradientDrawable(GradientDrawable.Orientation.TL_BR, intArrayOf(Dg.NIGHT, Dg.PLUM, Dg.WINE_FIXED))
            visibility = View.GONE
        }
        miniTitle = TextView(this).apply { setTextColor(Color.WHITE); textSize = 15f; maxLines = 1; ellipsize = android.text.TextUtils.TruncateAt.END }
        mini.addView(miniTitle, LinearLayout.LayoutParams(0, WRAP, 1f))
        fun ctl(label: String, go: () -> Unit) = TextView(this).apply {
            text = label; textSize = 22f; setTextColor(Color.WHITE); gravity = Gravity.CENTER; setOnClickListener { go() }
        }
        mini.addView(ctl("⏮") { controller?.seekToPreviousMediaItem() }, LinearLayout.LayoutParams(dp(48), dp(48)))
        miniPlay = ctl("▶") { controller?.let { if (it.isPlaying) it.pause() else it.play() } }
        mini.addView(miniPlay, LinearLayout.LayoutParams(dp(48), dp(48)))
        mini.addView(ctl("⏭") { controller?.seekToNextMediaItem() }, LinearLayout.LayoutParams(dp(48), dp(48)))
        root.addView(mini)
        setContentView(root)
        if (savedInstanceState == null) Splash.show(this, tr("Digonto Player"))
        drawTabs()
        askAndLoad()
        handleView(intent)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handleView(intent)
    }

    private fun handleView(i: Intent?) {
        if (i?.action == Intent.ACTION_VIEW) i.data?.let { playItems(listOf(MediaItem.fromUri(it)), 0) }
        i?.action = null
    }

    override fun onStart() {
        super.onStart()
        val token = SessionToken(this, ComponentName(this, PlaybackService::class.java))
        val f = MediaController.Builder(this, token).buildAsync()
        f.addListener({
            controller = f.get()
            controller?.addListener(object : Player.Listener {
                override fun onEvents(player: Player, events: Player.Events) = drawMini()
            })
            drawMini()
            pending?.invoke(); pending = null
        }, MoreExecutors.directExecutor())
    }

    override fun onStop() {
        super.onStop()
        controller?.release()
        controller = null
    }

    private fun askAndLoad() {
        val need = if (Build.VERSION.SDK_INT >= 33) arrayOf(Manifest.permission.READ_MEDIA_AUDIO, Manifest.permission.READ_MEDIA_VIDEO, Manifest.permission.POST_NOTIFICATIONS)
                   else arrayOf(Manifest.permission.READ_EXTERNAL_STORAGE)
        if (need.take(if (Build.VERSION.SDK_INT >= 33) 2 else 1).all { ContextCompat.checkSelfPermission(this, it) == PackageManager.PERMISSION_GRANTED }) load()
        else ask.launch(need)
    }

    private fun load() {
        lifecycleScope.launch {
            val (m, v) = withContext(Dispatchers.IO) { Library.music(this@MainActivity) to Library.videos(this@MainActivity) }
            music = m; videos = v
            drawTabs(); fill()
        }
    }

    private fun drawTabs() {
        tabs.removeAllViews()
        for ((label, vid) in listOf("Music (${music.size})" to false, "Videos (${videos.size})" to true)) {
            val on = vid == showVideos
            tabs.addView(TextView(this).apply {
                text = label
                textSize = 14f
                gravity = Gravity.CENTER
                setPadding(dp(14), dp(8), dp(14), dp(8))
                setTextColor(if (on) Dg.DEEP else Dg.INK)
                background = if (on) GradientDrawable(GradientDrawable.Orientation.LEFT_RIGHT, intArrayOf(Dg.ROSE, Dg.AMBER)).apply { cornerRadius = dpf(18f) }
                             else GradientDrawable().apply { cornerRadius = dpf(18f); setColor(Dg.CARD); setStroke(dp(1), Dg.LINE) }
                setOnClickListener { showVideos = vid; drawTabs(); fill() }
            }, LinearLayout.LayoutParams(0, WRAP, 1f).apply { marginEnd = dp(8) })
        }
    }

    private fun fill() {
        list.removeAllViews()
        val items = if (showVideos) videos else music
        if (items.isEmpty()) {
            list.addView(TextView(this).apply {
                text = if (showVideos) "No videos found on this phone." else "No music found on this phone.\nUse Open to play a file from anywhere."
                textSize = 14f
                setTextColor(Dg.SOFT)
                setPadding(dp(4), dp(12), 0, 0)
            })
            return
        }
        items.forEachIndexed { i, m ->
            val row = LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL
                setPadding(dp(14), dp(10), dp(14), dp(10))
                background = GradientDrawable().apply { cornerRadius = dpf(14f); setColor(Dg.CARD); setStroke(dp(1), Dg.LINE) }
                setOnClickListener {
                    if (m.video) startActivity(Intent(this@MainActivity, VideoActivity::class.java).setData(m.uri))
                    else playItems(music.map { Library.item(it) }, i)
                }
            }
            row.addView(TextView(this).apply {
                text = m.title; textSize = 15f; setTextColor(Dg.INK); maxLines = 1; ellipsize = android.text.TextUtils.TruncateAt.END
                setTypeface(typeface, Typeface.BOLD)
            })
            row.addView(TextView(this).apply {
                text = listOfNotNull(m.artist.ifEmpty { null }, time(m.ms)).joinToString(" · ")
                textSize = 12f; setTextColor(Dg.SOFT)
            })
            list.addView(row, LinearLayout.LayoutParams(MATCH, WRAP).apply { bottomMargin = dp(8) })
        }
    }

    private fun playItems(items: List<MediaItem>, start: Int) {
        val c = controller
        if (c == null) { pending = { playItems(items, start) }; return }
        c.setMediaItems(items, start, 0)
        c.prepare()
        c.play()
    }

    private fun drawMini() {
        val c = controller ?: return
        val item = c.currentMediaItem
        mini.visibility = if (item == null) View.GONE else View.VISIBLE
        miniTitle.text = listOfNotNull(item?.mediaMetadata?.title?.toString(), item?.mediaMetadata?.artist?.toString()).joinToString(" · ")
            .ifEmpty { item?.localConfiguration?.uri?.lastPathSegment ?: "" }
        miniPlay.text = if (c.isPlaying) "⏸" else "▶"
    }

    private fun time(ms: Long): String {
        val s = ms / 1000
        return if (s >= 3600) "%d:%02d:%02d".format(s / 3600, s % 3600 / 60, s % 60) else "%d:%02d".format(s / 60, s % 60)
    }
}
