import SwiftUI
import UIKit
import AVKit
import MediaPlayer
import UniformTypeIdentifiers

// Digonto Player for iPhone and iPad: plays your own music and videos. Add files from the Files app (or put
// them in On My iPhone › Digonto Player); music keeps playing in the background with lock-screen controls.
// No internet, no account.

enum Dg {
    /// cards and bars: white in light mode, dark plum in dark mode
    static let card = dyn(0xFFFFFF, 0x221A36)
    static let wineFixed = Color(red: 0x8A / 255, green: 0x21 / 255, blue: 0x50 / 255)
    /// a colour that follows the device: light-mode value, dark-mode value
    static func dyn(_ light: UInt32, _ dark: UInt32) -> Color {
        func c(_ v: UInt32) -> UIColor { UIColor(red: CGFloat((v >> 16) & 255) / 255, green: CGFloat((v >> 8) & 255) / 255, blue: CGFloat(v & 255) / 255, alpha: 1) }
        return Color(UIColor { $0.userInterfaceStyle == .dark ? c(dark) : c(light) })
    }
    static let night = Color(red: 0x1D / 255, green: 0x15 / 255, blue: 0x48 / 255)
    static let plum = Color(red: 0x4A / 255, green: 0x1F / 255, blue: 0x6E / 255)
    static let wine = dyn(0x8A2150, 0xFF8FA8)      // text/icons: wine in light, soft rose in dark
    static let ink = dyn(0x1B1040, 0xF3EEFA)
    static let soft = dyn(0x8A7FA6, 0xA99FC4)
    static let paper = dyn(0xF6F2FA, 0x2B2240)
    static let rose = Color(red: 1, green: 0x6F / 255, blue: 0x8E / 255)
    static let amber = Color(red: 1, green: 0xB0 / 255, blue: 0x5A / 255)
    static let deep = dyn(0x2A1241, 0xFFFFFF)
    static let dusk = LinearGradient(colors: [night, plum, wineFixed], startPoint: .topLeading, endPoint: .bottomTrailing)
    static let main = LinearGradient(colors: [rose, amber], startPoint: .leading, endPoint: .trailing)
}

struct Media: Identifiable, Hashable {
    let url: URL
    let video: Bool
    var id: String { url.path }
    var title: String { url.deletingPathExtension().lastPathComponent }
}

final class Library: NSObject, ObservableObject {
    static let audioExt: Set<String> = ["mp3", "m4a", "aac", "wav", "aiff", "aif", "flac", "caf", "alac"]
    static let videoExt: Set<String> = ["mp4", "m4v", "mov", "3gp"]

    @Published var music: [Media] = []
    @Published var videos: [Media] = []
    @Published var current: Media?
    @Published var playing = false
    @Published var position: Double = 0
    @Published var length: Double = 0
    private var queue: [Media] = []
    private var index = 0
    private let player = AVPlayer()
    private var observer: Any?
    let folder = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]

    override init() {
        super.init()
        reload()
        observer = player.addPeriodicTimeObserver(forInterval: CMTime(seconds: 0.5, preferredTimescale: 600), queue: .main) { [weak self] t in
            guard let self else { return }
            self.position = t.seconds
            if let d = self.player.currentItem?.duration.seconds, d.isFinite { self.length = d }
            self.playing = self.player.rate > 0
            self.nowPlaying()
        }
        NotificationCenter.default.addObserver(self, selector: #selector(ended), name: .AVPlayerItemDidPlayToEndTime, object: nil)
        let c = MPRemoteCommandCenter.shared()
        c.playCommand.addTarget { [weak self] _ in self?.player.play(); return .success }
        c.pauseCommand.addTarget { [weak self] _ in self?.player.pause(); return .success }
        c.togglePlayPauseCommand.addTarget { [weak self] _ in self?.toggle(); return .success }
        c.nextTrackCommand.addTarget { [weak self] _ in self?.next(); return .success }
        c.previousTrackCommand.addTarget { [weak self] _ in self?.previous(); return .success }
        c.changePlaybackPositionCommand.addTarget { [weak self] e in
            if let e = e as? MPChangePlaybackPositionCommandEvent { self?.seek(e.positionTime) }
            return .success
        }
    }

    func reload() {
        var m: [Media] = [], v: [Media] = []
        if let en = FileManager.default.enumerator(at: folder, includingPropertiesForKeys: nil) {
            for case let u as URL in en {
                let e = u.pathExtension.lowercased()
                if Library.audioExt.contains(e) { m.append(Media(url: u, video: false)) }
                else if Library.videoExt.contains(e) { v.append(Media(url: u, video: true)) }
            }
        }
        music = m.sorted { $0.title.localizedCaseInsensitiveCompare($1.title) == .orderedAscending }
        videos = v.sorted { $0.title.localizedCaseInsensitiveCompare($1.title) == .orderedAscending }
    }

    /** copy picked files into the app's folder, so they stay playable */
    func add(_ urls: [URL]) {
        for u in urls {
            let ok = u.startAccessingSecurityScopedResource()
            defer { if ok { u.stopAccessingSecurityScopedResource() } }
            var dest = folder.appendingPathComponent(u.lastPathComponent)
            var k = 2
            while FileManager.default.fileExists(atPath: dest.path) {
                dest = folder.appendingPathComponent("\(u.deletingPathExtension().lastPathComponent) (\(k)).\(u.pathExtension)"); k += 1
            }
            try? FileManager.default.copyItem(at: u, to: dest)
        }
        reload()
    }

    func delete(_ m: Media) {
        if current == m { stop() }
        try? FileManager.default.removeItem(at: m.url)
        reload()
    }

    // MARK: music
    func play(_ list: [Media], at i: Int) {
        guard list.indices.contains(i) else { return }
        try? AVAudioSession.sharedInstance().setCategory(.playback)
        try? AVAudioSession.sharedInstance().setActive(true)
        queue = list; index = i
        load()
    }

    private func load() {
        let m = queue[index]
        current = m
        position = 0; length = 0
        player.replaceCurrentItem(with: AVPlayerItem(url: m.url))
        player.play()
        playing = true
        nowPlaying()
    }

    func toggle() { if player.rate > 0 { player.pause() } else { player.play() }; playing = player.rate > 0 }
    func next() { guard !queue.isEmpty else { return }; index = (index + 1) % queue.count; load() }
    func previous() {
        guard !queue.isEmpty else { return }
        if position > 3 { seek(0); return }
        index = (index - 1 + queue.count) % queue.count; load()
    }
    func seek(_ t: Double) { player.seek(to: CMTime(seconds: t, preferredTimescale: 600)); position = t }
    func stop() { player.pause(); player.replaceCurrentItem(with: nil); current = nil; playing = false; MPNowPlayingInfoCenter.default().nowPlayingInfo = nil }
    func pauseForVideo() { player.pause() }

    @objc private func ended(_ n: Notification) {
        guard (n.object as? AVPlayerItem) === player.currentItem else { return }
        DispatchQueue.main.async { if self.index + 1 < self.queue.count { self.next() } else { self.playing = false } }
    }

    private func nowPlaying() {
        guard let m = current else { return }
        MPNowPlayingInfoCenter.default().nowPlayingInfo = [
            MPMediaItemPropertyTitle: m.title,
            MPMediaItemPropertyArtist: "Digonto Player",
            MPMediaItemPropertyPlaybackDuration: length,
            MPNowPlayingInfoPropertyElapsedPlaybackTime: position,
            MPNowPlayingInfoPropertyPlaybackRate: player.rate,
        ]
    }
}

@main
struct DigontoPlayerApp: App {
    @StateObject private var lib = Library()
    var body: some Scene {
        WindowGroup {
            OpeningHost(title: "Digonto Player") {
     HomeView().environmentObject(lib).tint(Dg.wine) 
            }
        }
    }
}

struct HomeView: View {
    @EnvironmentObject var lib: Library
    @Environment(\.scenePhase) private var phase
    @State private var videos = false
    @State private var adding = false
    @State private var watching: Media?

    var body: some View {
        VStack(spacing: 0) {
            VStack(alignment: .leading, spacing: 12) {
                HStack {
                    VStack(alignment: .leading, spacing: 2) {
                        Text("Digonto Player").font(.title2.bold()).foregroundStyle(.white)
                        Text("Your music and videos - offline").font(.caption).foregroundStyle(.white.opacity(0.75))
                    }
                    Spacer()
                    Button { adding = true } label: {
                        Label("Add", systemImage: "plus").font(.subheadline.bold()).foregroundStyle(.white)
                            .padding(.horizontal, 14).padding(.vertical, 8).background(Dg.main).clipShape(Capsule())
                    }
                }
                HStack(spacing: 8) {
                    tab("Music (\(lib.music.count))", !videos) { videos = false }
                    tab("Videos (\(lib.videos.count))", videos) { videos = true }
                }
            }
            .padding(.horizontal, 18).padding(.vertical, 14)
            .background(Dg.dusk)

            let items = videos ? lib.videos : lib.music
            List {
                if items.isEmpty {
                    Text("Tap Add to bring in files from the Files app, or put them in On My iPhone › Digonto Player.")
                        .foregroundStyle(Dg.soft).listRowBackground(Color.clear)
                }
                ForEach(Array(items.enumerated()), id: \.element.id) { i, m in
                    Button {
                        if m.video { lib.pauseForVideo(); watching = m } else { lib.play(lib.music, at: i) }
                    } label: {
                        HStack(spacing: 12) {
                            Image(systemName: m.video ? "film" : (lib.current == m && lib.playing ? "speaker.wave.2.fill" : "music.note"))
                                .foregroundStyle(Dg.wine).frame(width: 26)
                            Text(m.title).foregroundStyle(Dg.ink).lineLimit(2)
                        }.padding(.vertical, 4)
                    }
                    .swipeActions { Button(role: .destructive) { lib.delete(m) } label: { Label("Remove", systemImage: "trash") } }
                }
            }
            .listStyle(.plain)
            .refreshable { lib.reload() }

            if lib.current != nil { miniPlayer }
        }
        .background(Dg.paper)
        .fileImporter(isPresented: $adding, allowedContentTypes: [.audio, .movie, .video], allowsMultipleSelection: true) { r in
            if case .success(let urls) = r { lib.add(urls) }
        }
        .fullScreenCover(item: $watching) { m in VideoView(media: m) }
        .onChange(of: phase) { _, p in if p == .active { lib.reload() } }
    }

    private func tab(_ t: String, _ on: Bool, _ go: @escaping () -> Void) -> some View {
        Button(action: go) {
            Text(t).font(.subheadline).frame(maxWidth: .infinity).padding(.vertical, 8)
                .foregroundStyle(on ? Dg.deep : .white)
                .background(on ? AnyShapeStyle(Dg.main) : AnyShapeStyle(Color.white.opacity(0.14)))
                .clipShape(Capsule())
        }
    }

    private var miniPlayer: some View {
        VStack(spacing: 6) {
            Slider(value: Binding(get: { lib.position }, set: { lib.seek($0) }), in: 0...max(lib.length, 0.1))
                .tint(Dg.rose)
            HStack(spacing: 18) {
                Text(lib.current?.title ?? "").font(.subheadline.bold()).foregroundStyle(.white).lineLimit(1)
                Spacer()
                Button { lib.previous() } label: { Image(systemName: "backward.fill") }
                Button { lib.toggle() } label: { Image(systemName: lib.playing ? "pause.fill" : "play.fill").font(.title2) }
                Button { lib.next() } label: { Image(systemName: "forward.fill") }
            }.foregroundStyle(.white)
        }
        .padding(.horizontal, 18).padding(.vertical, 12)
        .background(Dg.dusk)
    }
}

struct VideoView: View {
    let media: Media
    @Environment(\.dismiss) private var dismiss
    @State private var player: AVPlayer?

    var body: some View {
        ZStack(alignment: .topLeading) {
            Color.black.ignoresSafeArea()
            if let p = player { VideoPlayer(player: p).ignoresSafeArea() }
            Button { player?.pause(); dismiss() } label: {
                Image(systemName: "xmark").font(.headline).foregroundStyle(.white)
                    .frame(width: 40, height: 40).background(.ultraThinMaterial).clipShape(Circle())
            }.padding(16)
        }
        .onAppear {
            try? AVAudioSession.sharedInstance().setCategory(.playback)
            let p = AVPlayer(url: media.url)
            player = p
            p.play()
        }
        .onDisappear { player?.pause() }
        .statusBarHidden()
    }
}
