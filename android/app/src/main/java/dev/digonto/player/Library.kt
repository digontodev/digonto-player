package dev.digonto.player

import android.content.ContentUris
import android.content.Context
import android.net.Uri
import android.provider.MediaStore
import androidx.media3.common.MediaItem
import androidx.media3.common.MediaMetadata
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.session.MediaSession
import androidx.media3.session.MediaSessionService

/** one song or video on the phone */
data class Media(val uri: Uri, val title: String, val artist: String, val album: String, val ms: Long, val video: Boolean)

object Library {
    fun music(ctx: Context): List<Media> = query(ctx, false)
    fun videos(ctx: Context): List<Media> = query(ctx, true)

    private fun query(ctx: Context, video: Boolean): List<Media> {
        val base = if (video) MediaStore.Video.Media.EXTERNAL_CONTENT_URI else MediaStore.Audio.Media.EXTERNAL_CONTENT_URI
        val cols = if (video) arrayOf(MediaStore.MediaColumns._ID, MediaStore.MediaColumns.TITLE, MediaStore.MediaColumns.DURATION, MediaStore.MediaColumns.DISPLAY_NAME)
                   else arrayOf(MediaStore.Audio.Media._ID, MediaStore.Audio.Media.TITLE, MediaStore.Audio.Media.DURATION,
                                MediaStore.Audio.Media.DISPLAY_NAME, MediaStore.Audio.Media.ARTIST, MediaStore.Audio.Media.ALBUM)
        val where = if (video) null else "${MediaStore.Audio.Media.IS_MUSIC} != 0 OR ${MediaStore.Audio.Media.DURATION} > 30000"
        val sort = if (video) "${MediaStore.MediaColumns.DATE_ADDED} DESC" else "${MediaStore.Audio.Media.TITLE} COLLATE NOCASE"
        val out = ArrayList<Media>()
        try {
            ctx.contentResolver.query(base, cols, where, null, sort)?.use { c ->
                while (c.moveToNext()) {
                    val id = c.getLong(0)
                    val title = c.getString(1)?.takeIf { it.isNotBlank() } ?: c.getString(3) ?: "?"
                    val artist = if (video) "" else c.getString(4)?.takeIf { it != "<unknown>" } ?: ""
                    val album = if (video) "" else c.getString(5) ?: ""
                    out.add(Media(ContentUris.withAppendedId(base, id), title, artist, album, c.getLong(2), video))
                }
            }
        } catch (_: Exception) { }
        return out
    }

    fun item(m: Media): MediaItem = MediaItem.Builder()
        .setUri(m.uri)
        .setMediaId(m.uri.toString())
        .setMediaMetadata(MediaMetadata.Builder().setTitle(m.title).setArtist(m.artist.ifEmpty { null }).setAlbumTitle(m.album.ifEmpty { null }).build())
        .build()
}

/** keeps music playing with the screen off and shows the lock-screen / notification controls */
class PlaybackService : MediaSessionService() {
    private var session: MediaSession? = null

    override fun onCreate() {
        super.onCreate()
        val player = ExoPlayer.Builder(this)
            .setAudioAttributes(androidx.media3.common.AudioAttributes.Builder()
                .setUsage(androidx.media3.common.C.USAGE_MEDIA)
                .setContentType(androidx.media3.common.C.AUDIO_CONTENT_TYPE_MUSIC).build(), true)
            .setHandleAudioBecomingNoisy(true)          // headphones out: pause
            .build()
        session = MediaSession.Builder(this, player).build()
    }

    override fun onGetSession(controllerInfo: MediaSession.ControllerInfo): MediaSession? = session

    override fun onTaskRemoved(rootIntent: android.content.Intent?) {
        val p = session?.player
        if (p == null || !p.playWhenReady || p.mediaItemCount == 0) stopSelf()
    }

    override fun onDestroy() {
        session?.run { player.release(); release() }
        session = null
        super.onDestroy()
    }
}
