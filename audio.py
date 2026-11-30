"""Audio helpers injected as the global ``audio`` object in scripts.

    audio.play("sounds/jump.wav", volume=0.5, fade_in=0.1)
    audio.set_music("sounds/theme.ogg", loop=True, fade_in=1.0)
    audio.crossfade_music("sounds/calm.ogg", duration=2.0)
    audio.fade_music(1.5)

Music uses two reserved mixer channels so tracks can overlap during a
crossfade. As with sound effects, pygame loads each file into memory.
"""


class AudioManager:
    def __init__(self):
        self._cache = {}       # path -> pygame.mixer.Sound
        self._channels = []    # (SFX channel, per-sound volume)
        self._music_path = None
        self._music_channels = None
        self._music_channel_index = 0
        self._music_channel_volumes = [1.0, 1.0]
        self._sfx_volume = 1.0
        self._music_volume = 1.0

    @staticmethod
    def _clamp(value):
        return max(0.0, min(1.0, float(value)))

    @staticmethod
    def _fade_ms(seconds):
        return max(0, int(float(seconds) * 1000))

    def _load(self, path):
        import pygame
        if path in self._cache:
            return self._cache[path]
        try:
            sound = pygame.mixer.Sound(path)
            self._cache[path] = sound
            return sound
        except Exception as e:
            print(f"[audio] Failed to load '{path}': {e}")
            return None

    def _ensure_music_channels(self):
        """Reserve two mixer channels so music tracks can crossfade."""
        import pygame
        if self._music_channels is None:
            if pygame.mixer.get_num_channels() < 16:
                pygame.mixer.set_num_channels(16)
            pygame.mixer.set_reserved(2)
            self._music_channels = [pygame.mixer.Channel(0), pygame.mixer.Channel(1)]
        return self._music_channels

    def play(self, path, volume=1.0, loop=False, fade_in=0.0):
        """Play a sound effect and return its channel, or None on failure."""
        sound = self._load(path)
        if sound is None:
            return None
        try:
            channel = sound.play(-1 if loop else 0, fade_ms=self._fade_ms(fade_in))
            if channel:
                base_volume = self._clamp(volume)
                channel.set_volume(base_volume * self._sfx_volume)
                self._channels.append((channel, base_volume))
            return channel
        except Exception as e:
            print(f"[audio] play error: {e}")
            return None

    def stop_all(self, fade_out=0.0):
        """Stop tracked sound effects; an optional duration fades them out."""
        fade_ms = self._fade_ms(fade_out)
        for channel, _ in self._channels:
            try:
                channel.fadeout(fade_ms) if fade_ms else channel.stop()
            except Exception:
                pass
        self._channels = []

    def set_music(self, path, loop=True, volume=1.0, fade_in=0.0):
        """Start a music track, optionally fading it in over seconds."""
        try:
            sound = self._load(path)
            if sound is None:
                return
            channels = self._ensure_music_channels()
            for channel in channels:
                channel.stop()
            self._music_channel_index = 0
            self._music_channel_volumes[0] = self._clamp(volume)
            channel = channels[0]
            channel.set_volume(self._music_channel_volumes[0] * self._music_volume)
            channel.play(sound, loops=-1 if loop else 0,
                         fade_ms=self._fade_ms(fade_in))
            self._music_path = path
        except Exception as e:
            print(f"[audio] set_music error: {e}")

    def crossfade_music(self, path, duration=1.0, loop=True, volume=1.0):
        """Fade in a new track while fading the current one out."""
        try:
            if not self._music_path:
                return self.set_music(path, loop=loop, volume=volume,
                                      fade_in=duration)
            if path == self._music_path:
                return
            sound = self._load(path)
            if sound is None:
                return
            channels = self._ensure_music_channels()
            old_index = self._music_channel_index
            new_index = 1 - old_index
            old_channel, new_channel = channels[old_index], channels[new_index]
            # A rapid second crossfade discards the previous fading track.
            new_channel.stop()
            self._music_channel_volumes[new_index] = self._clamp(volume)
            new_channel.set_volume(self._music_channel_volumes[new_index] * self._music_volume)
            fade_ms = self._fade_ms(duration)
            new_channel.play(sound, loops=-1 if loop else 0, fade_ms=fade_ms)
            old_channel.fadeout(fade_ms) if fade_ms else old_channel.stop()
            self._music_channel_index = new_index
            self._music_path = path
        except Exception as e:
            print(f"[audio] crossfade error: {e}")

    def fade_music(self, duration=1.0):
        """Fade out and stop music over the given number of seconds."""
        if self._music_channels is not None:
            fade_ms = self._fade_ms(duration)
            for channel in self._music_channels:
                try:
                    channel.fadeout(fade_ms) if fade_ms else channel.stop()
                except Exception:
                    pass
        self._music_path = None

    def stop_music(self):
        """Stop music immediately."""
        self.fade_music(0)

    def set_sfx_volume(self, volume):
        """Set the master sound-effects volume from 0 (silent) to 1."""
        self._sfx_volume = self._clamp(volume)
        playing = []
        for channel, base_volume in self._channels:
            try:
                if channel.get_busy():
                    channel.set_volume(base_volume * self._sfx_volume)
                    playing.append((channel, base_volume))
            except Exception:
                pass
        self._channels = playing

    def set_music_volume(self, volume):
        """Set the music master volume from 0 (silent) to 1."""
        self._music_volume = self._clamp(volume)
        if self._music_channels is not None:
            for index, channel in enumerate(self._music_channels):
                try:
                    channel.set_volume(self._music_channel_volumes[index] * self._music_volume)
                except Exception:
                    pass

    def reset(self):
        """Stop playback and clear cached audio when Play mode ends."""
        self.stop_all()
        self.stop_music()
        self._cache = {}
        self._music_channels = None
