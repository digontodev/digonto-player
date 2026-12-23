package dev.digonto.player

import android.graphics.Color
import android.os.Bundle
import android.view.WindowManager
import android.widget.FrameLayout
import androidx.appcompat.app.AppCompatActivity
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import androidx.media3.common.MediaItem
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.ui.PlayerView

/** a video full screen, with the standard controls; the position is kept when the phone turns */
class VideoActivity : AppCompatActivity() {

    private var player: ExoPlayer? = null
    private lateinit var view: PlayerView
    private var position = 0L

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        WindowCompat.setDecorFitsSystemWindows(window, false)
        WindowInsetsControllerCompat(window, window.decorView).apply {
            hide(WindowInsetsCompat.Type.systemBars())
            systemBarsBehavior = WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
        }
        position = savedInstanceState?.getLong("pos") ?: 0L
        view = PlayerView(this).apply { setBackgroundColor(Color.BLACK); keepScreenOn = true }
        setContentView(FrameLayout(this).apply { addView(view) })
    }

    override fun onStart() {
        super.onStart()
        val uri = intent.data ?: run { finish(); return }
        player = ExoPlayer.Builder(this).build().also {
            view.player = it
            it.setMediaItem(MediaItem.fromUri(uri))
            it.seekTo(position)
            it.prepare()
            it.play()
        }
    }

    override fun onStop() {
        super.onStop()
        position = player?.currentPosition ?: position
        player?.release()
        player = null
    }

    override fun onSaveInstanceState(out: Bundle) {
        super.onSaveInstanceState(out)
        out.putLong("pos", player?.currentPosition ?: position)
    }
}
