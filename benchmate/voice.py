"""Hearing and speaking, entirely on this laptop. No sound ever leaves it.

A tiny model listens for the wake word all the time, at a few percent of one processor core. Only
after it hears the wake word is a request turned into text, and only until you stop talking. For
voices that model misses, the first two seconds of a sentence are also compared with the wake phrase
as words, and thrown away at once.
"""

from __future__ import annotations

import queue
import re
import threading
import time
from collections import deque
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np

from .echo import Echo

RATE = 16_000
BLOCK = 1600  # a tenth of a second
STUCK = 20  # seconds without any sign of life from the microphone's thread
WAKE_WORDS = ("hey jarvis", "hey benchmate")
# The wake word model only decides at fixed moments, so listeners start at staggered times.
STAGGER = (0, 6400, 12800)
NO_SPEECH, PAUSE, LONGEST = 6.0, 0.75, 30.0
# Nobody stops there, so more is coming: "send it to..."
HESITATION = 2.0
HANGING = re.compile(r"\b(?:and|then|to|on|in|into|the|a|an|my|with|from|for|of|by|called|named|or"
                     r"|but|saying|that says|because|um|uh|hmm)\W*$", re.I)
# Said while it talks, these end or pause it, also without the wake phrase
STOPS = {"stop", "enough", "cancel", "quiet", "shut"}
WAITS = {"wait", "listen", "hold"}
FOLLOW_UP = 7.0
VOICES = {
    "Clara": 0, "Nora": 1, "Maya": 2, "Elena": 3, "Ivy": 4,
    "Adam": 5, "Leo": 6, "Noah": 7, "Owen": 8, "Theo": 9,
}
SLOWEST, FASTEST = 0.7, 1.6


def _only(folder: Path, start: str) -> str:
    return str(next(folder.glob(f"{start}*.onnx")))


class WakeWord:
    def __init__(self, folder: Path, words: list[str]):
        import sentencepiece
        import sherpa_onnx

        pieces = sentencepiece.SentencePieceProcessor(model_file=str(folder / "bpe.model"))
        lines = []
        for word in words:
            word = re.sub(r"[^A-Z' ]", "", word.upper()).strip()
            tokens = " ".join(pieces.encode(word, out_type=str))
            lines.append(f"{tokens} :2.0 #0.12 @{word.replace(' ', '_')}")
        file = folder / "keywords.txt"
        file.write_text("\n".join(lines) + "\n", encoding="utf-8")
        self.spotter = sherpa_onnx.KeywordSpotter(
            tokens=str(folder / "tokens.txt"), encoder=_only(folder, "encoder"),
            decoder=_only(folder, "decoder"), joiner=_only(folder, "joiner"),
            keywords_file=str(file), num_threads=1,
        )
        self.reset()

    def reset(self) -> None:
        self.streams = []
        for silence in STAGGER:
            stream = self.spotter.create_stream()
            stream.accept_waveform(RATE, np.full(silence, 1e-5, np.float32))
            self.streams.append(stream)

    def heard(self, block: np.ndarray) -> bool:
        found = False
        for stream in self.streams:
            stream.accept_waveform(RATE, block)
            while self.spotter.is_ready(stream):
                self.spotter.decode_stream(stream)
                found = found or bool(self.spotter.get_result(stream))
        if found:
            self.reset()
        return found


class Transcriber:
    def __init__(self, folder: Path):
        import sherpa_onnx

        if (folder / "joiner.int8.onnx").exists():
            self.model = sherpa_onnx.OfflineRecognizer.from_transducer(
                _only(folder, "encoder"), _only(folder, "decoder"), _only(folder, "joiner"),
                str(folder / "tokens.txt"), num_threads=4, model_type="nemo_transducer",
            )
        else:
            self.model = sherpa_onnx.OfflineRecognizer.from_moonshine(
                _only(folder, "preprocess"), _only(folder, "encode"),
                _only(folder, "uncached_decode"), _only(folder, "cached_decode"),
                str(folder / "tokens.txt"), num_threads=4,
            )

    def text(self, sound: np.ndarray) -> str:
        quiet = np.zeros(RATE // 4, np.float32)
        stream = self.model.create_stream()
        stream.accept_waveform(RATE, np.concatenate([quiet, sound, quiet]))
        self.model.decode_stream(stream)
        return stream.result.text.strip()


class Ahead:
    """Works out words while the microphone keeps being read. One at a time, never queueing."""

    def __init__(self, transcriber: Transcriber):
        self.transcriber = transcriber
        self.pool = ThreadPoolExecutor(1, "words")
        self.job = None
        self.covers = 0  # how much of the sound the running job includes
        self.took = 0.0

    def start(self, sound: list[np.ndarray]) -> None:
        def work(blocks=tuple(sound)):
            began = time.monotonic()
            text = self.transcriber.text(np.concatenate(blocks))
            self.took = time.monotonic() - began
            return text
        self.covers = len(sound)
        self.job = self.pool.submit(work)

    def take(self, wait: bool = False) -> str | None:
        if self.job is None or not (wait or self.job.done()):
            return None
        job, self.job = self.job, None
        return job.result()


class SpeechDetector:
    def __init__(self, file: Path):
        import sherpa_onnx

        config = sherpa_onnx.VadModelConfig()
        config.silero_vad.model = str(file)
        config.silero_vad.threshold = 0.5
        config.silero_vad.min_silence_duration = 0.25
        config.silero_vad.min_speech_duration = 0.15
        config.sample_rate = RATE
        self.vad = sherpa_onnx.VoiceActivityDetector(config, buffer_size_in_seconds=60)

    def reset(self) -> None:
        self.vad.reset()

    def speech(self, block: np.ndarray) -> bool:
        self.vad.accept_waveform(block)
        while not self.vad.empty():
            self.vad.pop()
        return self.vad.is_speech_detected()


class Speaker:
    """Turns text into sound one sentence at a time, so it starts talking almost at once."""

    def __init__(self, folder: Path, voice: str = "Adam", speed: float = 1.1):
        import sherpa_onnx

        self.voice, self.speed = VOICES.get(voice, 5), speed
        self._said: dict = {}
        files = {
            "duration_predictor": "duration_predictor.int8.onnx",
            "text_encoder": "text_encoder.int8.onnx",
            "vector_estimator": "vector_estimator.int8.onnx", "vocoder": "vocoder.int8.onnx",
            "tts_json": "tts.json", "unicode_indexer": "unicode_indexer.bin",
            "voice_style": "voice.bin",
        }
        model = sherpa_onnx.OfflineTtsSupertonicModelConfig(
            **{k: str(folder / v) for k, v in files.items()}
        )
        self.tts = sherpa_onnx.OfflineTts(sherpa_onnx.OfflineTtsConfig(
            model=sherpa_onnx.OfflineTtsModelConfig(supertonic=model, num_threads=4)
        ))
        self.settings = sherpa_onnx.GenerationConfig

    def use(self, voice: str, speed: float) -> None:
        """Takes effect with the next sentence."""
        self.voice, self.speed = VOICES.get(voice, 5), float(speed)

    def sound(self, text: str, sample: tuple[str, float] | None = None) -> tuple[np.ndarray, int]:
        """sample: a voice and speed for this text only."""
        settings = self.settings()
        settings.sid, settings.speed, settings.num_steps = self.voice, self.speed, 5
        if sample:
            settings.sid, settings.speed = VOICES.get(sample[0], 5), float(sample[1])
        settings.extra = {"lang": "en"}
        key = (text, settings.sid, settings.speed)
        if key in self._said:
            return self._said[key]
        made = self.tts.generate(text, settings)
        ready = np.asarray(made.samples, np.float32), made.sample_rate
        if len(text) < 60:  # "Done." and "On it." are said often: have them ready
            if len(self._said) > 60:
                self._said.clear()
            self._said[key] = ready
        return ready


SOUND = threading.RLock()  # the list of sound devices is not read while it is being renewed
PLAYING: set[int] = set()


def microphones() -> list[str]:
    """Names of the microphones Windows offers, without the ones that record what is played."""
    try:
        with SOUND:
            return list(_inputs())
    except Exception:  # no sound system
        return []


def _inputs() -> dict[str, int]:
    import sounddevice

    system = sounddevice.query_devices(kind="input")["hostapi"]
    found: dict[str, int] = {}
    for device in sounddevice.query_devices():
        if device["max_input_channels"] > 0 and device["hostapi"] == system and not re.search(
                r"stereo mix|loopback|mapper|what u hear", device["name"], re.I):
            found.setdefault(device["name"], device["index"])
    return found


class Microphone:
    """The real microphone. Tests use a stand-in with the same start, stop and blocks.

    If it gives only zeros, others can help out. It keeps being read, and wins as soon as it gives
    any sound, because some microphones send zeros whenever a room is quiet."""

    def __init__(self, name: str = ""):
        self.name = name  # "" is the one chosen in Windows
        self.blocks: queue.Queue = queue.Queue(maxsize=100)
        self.stream = None
        self.works = False  # it gave sound at least once
        self.helper = ""  # the other microphone that the last block came from
        self._others: dict[str, object] = {}
        self._latest: dict[str, np.ndarray] = {}
        self._loud: dict[str, float] = {}

    def _arrived(self, data, frames, when, status) -> None:
        block, helper = data[:, 0].copy(), ""
        if np.abs(block).max(initial=0) > 1e-6:
            self.works = True
        elif self._latest:
            name = max(self._loud, key=self._loud.get)
            block = self._latest.pop(name, block)
            helper = name
        try:
            self.blocks.put_nowait(block)
        except queue.Full:
            return
        self.helper = helper

    def fresh(self) -> Microphone:
        """The same one again, without anything that may be stuck, such as this lock."""
        global SOUND
        SOUND = threading.RLock()
        return Microphone(self.name)

    def another_way(self, turn: int) -> None:
        """Windows has several ways to reach a microphone. If the usual one gives nothing, the
        others often still work."""
        import sounddevice

        with SOUND:
            ways = [w for w in sounddevice.query_hostapis()
                    if w["default_input_device"] >= 0 and "WDM" not in w["name"]]
            way = ways[turn % len(ways)]
            options = {}
            if "WASAPI" in way["name"]:
                options["extra_settings"] = sounddevice.WasapiSettings(auto_convert=True)
            self.stream = self._open(way["default_input_device"], self._arrived, **options)

    def _open(self, device: int | None, callback, **options):
        import sounddevice

        stream = sounddevice.InputStream(samplerate=RATE, channels=1, blocksize=BLOCK,
                                         dtype="float32", callback=callback, device=device,
                                         **options)
        stream.start()
        return stream

    def start(self) -> None:
        with SOUND:
            self.stream = self._open(
                _inputs().get(self.name) if self.name else None, self._arrived)

    def ask_others(self) -> bool:
        """Listen to all other microphones as well. False if there are none."""
        import sounddevice

        try:
            used = self.name or sounddevice.query_devices(kind="input")["name"]
            others = {n: i for n, i in _inputs().items() if n != used}
        except Exception:
            return False
        for name, device in others.items():
            def arrived(data, frames, when, status, name=name):
                block = data[:, 0].copy()
                loud = float(np.sqrt(np.mean(block ** 2)))
                self._loud[name] = max(loud, 0.95 * self._loud.get(name, 0.0))
                self._latest[name] = block
            try:
                self._others[name] = self._open(device, arrived)
            except Exception:  # in use, or it only works in another format
                continue
        return bool(self._others)

    def drop_others(self) -> None:
        for stream in self._others.values():
            stream.close()
        self._others, self._latest, self._loud, self.helper = {}, {}, {}, ""

    def stop(self) -> None:
        self.drop_others()
        if self.stream:
            self.stream.close()
            self.stream = None

    def refresh(self) -> None:
        """Windows' list of sound devices is read once. Read it again after something changed."""
        import sounddevice

        with SOUND:
            if not PLAYING:  # that would be cut off
                sounddevice._terminate()
                sounddevice._initialize()


class Loudspeaker:
    def play(self, sound: np.ndarray, rate: int, stopped: Callable[[], bool],
             level: Callable[[float], None]) -> None:
        import sounddevice

        step, me = rate // 20, threading.get_ident()
        with SOUND:
            PLAYING.add(me)
        try:
            self._play(sounddevice, sound, rate, step, stopped, level)
        finally:
            PLAYING.discard(me)

    def _play(self, sounddevice, sound, rate, step, stopped, level) -> None:
        with sounddevice.OutputStream(samplerate=rate, channels=1, dtype="float32") as out:
            for i in range(0, len(sound), step):
                if stopped():
                    out.abort()
                    return
                part = sound[i:i + step]
                level(float(np.sqrt(np.mean(part ** 2))))
                out.write(part.reshape(-1, 1))


class Ears:
    """Notices a microphone that is switched off or the wrong one: it sends nothing but zeros."""

    def __init__(self, patience: float = 10):
        self.zeros, self.deaf, self.ever, self.patience = 0.0, False, False, patience

    def changed(self, block: np.ndarray) -> bool:
        before = self.deaf
        if np.abs(block).max(initial=0) > 1e-6:
            self.zeros, self.deaf, self.ever = 0.0, False, True
        else:
            # Only if no sound ever came: noise filters also send zeros in a silent room.
            self.zeros += len(block) / RATE
            self.deaf = self.deaf or not self.ever and self.zeros > self.patience
        return self.deaf != before


GREETINGS = {"hey", "hay", "hi", "hai", "he", "a", "eh", "okay", "ok", "hello", "yeah"}


def is_called(text: str, wake_words: list[str]) -> bool:
    """True if a sentence begins with the wake phrase, spelled roughly like it."""
    def like(one: str, other: str) -> float:
        return SequenceMatcher(None, one, other).ratio()
    words = re.findall(r"[a-z']+", text.lower())
    for phrase in wake_words:
        parts = phrase.split()
        whole, start = "".join(parts), words[:len(parts)]
        if words == parts[-1:] and len(words[0]) > 4:  # only the name, and nothing else
            return True
        if words and (words[0] == whole or "".join(words[:len(parts) + 1]) == whole):
            return True
        if len(start) == len(parts) and like(start[-1], parts[-1]) > 0.75 and (
                like("".join(start), whole) > 0.8
                or len(parts) == 2 and {parts[0], start[0]} <= GREETINGS):
            return True
    return False


class SecondEar:
    """Reads the first two seconds of a sentence, for voices the wake word model misses.

    Only while someone speaks after a pause. The words are compared and thrown away."""

    LOOKS = (11, 20)  # after 1.1 s, which is enough for the wake phrase, and once more after 2 s

    def __init__(self, detector: Path, transcriber: Transcriber, wake_words: list[str]):
        self.detector, self.transcriber = SpeechDetector(detector), transcriber
        self.wake_words = wake_words
        self.pool = ThreadPoolExecutor(1, "second-ear")
        self.words = ""
        self.job = None
        self.reset()

    def reset(self) -> None:
        self.before: deque = deque(maxlen=6)  # speech often starts softly, before it is noticed
        self.sentence: list[np.ndarray] = []
        self.quiet, self.looks, self.job = 0, 0, None

    def heard(self, block: np.ndarray) -> list[np.ndarray] | None:
        """The sentence so far, if it begins with the wake phrase."""
        speech = self.detector.speech(block)
        self.quiet = 0 if speech else self.quiet + 1
        if self.sentence:
            self.sentence.append(block)
        elif speech:
            self.sentence = [*self.before, block]
        else:
            self.before.append(block)
        if self.job and self.job.done():
            job, self.job = self.job, None
            self.words = job.result()
            if is_called(self.words, self.wake_words):
                found = self.sentence
                self.reset()
                return found
        long = len(self.sentence)
        if self.sentence and not self.job and self.looks < 2 and (
                long >= self.LOOKS[self.looks] or self.quiet >= 3 and long >= 7):
            self.looks = 2 if self.quiet >= 3 else self.looks + 1
            self.job = self.pool.submit(self.transcriber.text, np.concatenate(self.sentence))
        if self.sentence and self.quiet >= 6 and not self.job:
            last = self.sentence[-6:]
            self.reset()
            self.before.extend(last)
        elif long > 60:
            self.sentence = self.sentence[:1]  # a long talk: only its beginning mattered
        return None


def cuts_in(heard: str, saying: str) -> str:
    """What the user said over its own voice: "stop", "wait" or "". The microphone also hears the
    loudspeaker, so words like the ones it is just saying do not count."""
    own = re.findall(r"[a-z']+", saying.lower())
    for word in re.findall(r"[a-z']+", heard.lower()):
        for kind, words in (("stop", STOPS), ("wait", WAITS)):
            if word in words and not any(
                    SequenceMatcher(None, word, o).ratio() > 0.7 for o in own):
                return kind
    return ""


class Voice:
    """The conversation: asleep -> listening -> thinking -> speaking -> listening again.

    on_state(state), on_partial(text), on_level(0..1) keep the screen up to date.
    on_heard(text) gets each finished sentence and must return quickly.
    """

    def __init__(self, models: Path, on_heard: Callable[[str], None],
                 on_state: Callable[[str], None] = lambda s: None,
                 on_partial: Callable[[str], None] = lambda t: None,
                 on_level: Callable[[float], None] = lambda v: None,
                 on_wake: Callable[[], bool] = lambda: True,
                 on_ears: Callable[[str], None] = lambda text: None,
                 wake_words: list[str] | None = None, voice: str = "Adam", speed: float = 1.1,
                 microphone=None, loudspeaker=None):
        self.on_heard, self.on_state = on_heard, on_state
        self.on_partial, self.on_level, self.on_wake = on_partial, on_level, on_wake
        self.on_ears, self.ears, self._asked = on_ears, Ears(), False
        self.loudest, self.sound_test, self.problem = 0.0, None, ""
        self._said: list[np.ndarray] | None = None  # a request that came with the wake phrase
        self.wake_words = wake_words or list(WAKE_WORDS)
        self.wake = WakeWord(models / "wake", self.wake_words)
        self.detector = SpeechDetector(models / "speech" / "silero_vad.onnx")
        self.transcriber = Transcriber(models / "hearing")
        self.second = SecondEar(models / "speech" / "silero_vad.onnx", self.transcriber,
                                self.wake_words)
        self.speaker = Speaker(models / "voice", voice, speed)
        self.microphone = microphone or Microphone()
        self.loudspeaker = loudspeaker or Loudspeaker()
        self.state = "asleep"
        self.muted = False
        self._to_say: queue.Queue = queue.Queue()
        self._round = 0  # goes up when it is told to be quiet, which makes queued words stale
        self.working = False  # an answer is still being made
        self.notes: Callable[[str], None] | None = None  # gets everything said in a lecture
        self.quick: Callable[[str], bool] = lambda text: False  # needs no wait for more words
        self._closing = threading.Event()
        self._wanted = threading.Event()  # someone asked to listen without the wake word
        self._until = NO_SPEECH
        self._talking, self._number = False, 0
        self._saying: deque = deque(maxlen=3)  # the last sentences, to know its own voice
        self._over: deque = deque(maxlen=16)  # what the microphone hears while it talks
        self._over_job, self._over_count = None, 0
        self.echo = Echo()
        self._mouth, self._late = 0, 0.0  # which thread speaks, and when it should be done
        self._ear, self._tick = 0, 0.0  # which thread listens, and when it last did something
        self._lost = 0  # how often in a row no microphone could be opened
        self._recent: deque = deque(maxlen=int(1.2 * RATE / BLOCK))
        self._called = False  # by the wake word, so what was heard starts with a name

    def start(self) -> None:
        self.microphone.start()
        self._new_ear()
        self._new_mouth()
        threading.Thread(target=self._watch, daemon=True, name="watch").start()

    def _new_ear(self) -> None:
        self._ear += 1
        self._tick = time.monotonic()
        threading.Thread(target=self._hear, args=(self._ear,), daemon=True, name="hear").start()

    def _watch(self) -> None:
        """A sound driver can hang and never come back. Then start over with a new connection."""
        while not self._closing.wait(2):
            if time.monotonic() - self._tick > STUCK and hasattr(self.microphone, "fresh"):
                self.problem = "The microphone did not answer."
                self._set("asleep")  # before the new thread starts: it may be called right away
                self.microphone = self.microphone.fresh()
                self._new_ear()
                self._reopen()

    def _new_mouth(self) -> None:
        self._mouth += 1
        self._talking = False
        threading.Thread(target=self._speak, args=(self._mouth,), daemon=True,
                         name="speak").start()

    def close(self) -> None:
        self._closing.set()
        self._round += 1
        self._to_say.put(None)
        self.microphone.stop()

    def listen(self, seconds: float = NO_SPEECH) -> None:
        self._until = seconds
        self._wanted.set()

    def hush(self) -> None:
        self._round += 1

    def sample(self, name: str, speed: float) -> None:
        """Let the user hear a voice without changing to it."""
        self.hush()
        self._to_say.put((f"Hi, I'm {name}. This is how I sound.", False, self._round,
                          (name, speed)))

    def say(self, text: str, follow_up: bool = False) -> None:
        """Speak, then listen for an answer without the wake word if follow_up is set."""
        sentences = split_sentences(speakable(text))
        for i, sentence in enumerate(sentences):
            last = i == len(sentences) - 1
            self._to_say.put((sentence, follow_up and last, self._round, None))
        if not sentences and follow_up:
            self.listen(FOLLOW_UP)

    def finish(self, listen: bool) -> None:
        """The answer is complete. Rest, or listen for more, once all of it has been said."""
        self.working = False
        self._to_say.put(("", listen, self._round, None))

    def rest(self) -> None:
        self.working = False
        self._wanted.clear()
        self._set("asleep")

    @property
    def lost(self) -> bool:
        return self._lost > 0

    @property
    def busy_speaking(self) -> bool:
        """Told to be quiet, it counts as quiet at once, even if a sentence is still being made."""
        now = self._round
        return self._talking and self._number == now or any(
            job and job[2] == now for job in list(self._to_say.queue))

    def _set(self, state: str) -> None:
        if state != self.state:
            self.state = state
            self.on_state(state)

    def _next(self) -> np.ndarray | None:
        self._tick = time.monotonic()
        try:
            block = self.microphone.blocks.get(timeout=0.3)
        except queue.Empty:
            return None
        self.loudest = max(self.loudest, float(np.abs(block).max(initial=0)))
        if self.sound_test is not None:
            self.sound_test.append(block)
        if self.ears.changed(block):
            if self.ears.deaf and not self._asked and self._microphone("ask_others"):
                self._asked, self.ears = True, Ears(6)
            else:
                self.on_ears("silent" if self.ears.deaf else "")
        elif self._asked and getattr(self.microphone, "works", False):
            self._asked = False
            self._microphone("drop_others")
        return self.echo.clean(block)

    def _microphone(self, what: str):
        """Something only a real microphone can do."""
        return getattr(self.microphone, what, lambda: False)()

    def test_sound(self, seconds: float = 4) -> tuple[float, str]:
        """How loud the microphone is right now, 0 to 1, and the words in it."""
        self.loudest, self.sound_test = 0.0, []
        time.sleep(seconds)
        blocks, self.sound_test = self.sound_test, None
        words = self.transcriber.text(np.concatenate(blocks)) if blocks else ""
        return self.loudest, words

    def _hear(self, ear: int) -> None:
        self._silent_since = time.monotonic()
        self._segment: list[np.ndarray] = []
        while not self._closing.is_set() and ear == self._ear:
            try:
                self._hear_block(self._next())
            except Exception as error:  # one bad moment must not make it deaf for good
                self.problem = f"{type(error).__name__}: {error}"
                self._set("asleep")
                time.sleep(0.5)

    def _hear_block(self, block: np.ndarray | None) -> None:
        if self._talking and time.monotonic() > self._late:
            # A loudspeaker that went away can hang for good. Go on without waiting for it.
            self.problem = "The loudspeaker did not answer."
            self.hush()
            self._new_mouth()
            self._set("asleep")
        waiting = self.microphone.blocks
        if self.state == "asleep" and waiting.qsize() > 40:  # the laptop was too busy for 4 s
            while waiting.qsize() > 10:
                waiting.get_nowait()
        if block is None:
            # After sleep, or when a headset is plugged in, the microphone goes quiet.
            if time.monotonic() - self._silent_since > 3:
                self._reopen()
                self._silent_since = time.monotonic()
            if not self._wanted.is_set():
                return
        else:
            self._silent_since = time.monotonic()
            if self._lost >= 3:
                self.on_ears("")
            self._lost = 0
        if block is not None and self.notes and not self.muted and not self.busy_speaking:
            self._write_down(block, self._segment)
        if block is not None and not self.muted:
            self._recent.append(block)
            if self.wake.heard(block) and self.on_wake():
                self._wake()
            elif self.busy_speaking:
                self._while_talking(block)
            elif self.state != "listening":
                if (said := self.second.heard(block)) and self.on_wake():
                    self._wake()
                    self._said = said if self.clean(self.second.words) else None
        if self._wanted.is_set() and not self.busy_speaking:
            self._wanted.clear()
            if not self.muted:
                self._listen()

    def _while_talking(self, block: np.ndarray) -> None:
        """Let the user cut in with "stop" or "wait", without the wake phrase."""
        self._over.append(block)
        self._over_count += 1
        speech = self.second.detector.speech(block)
        if self._over_job and self._over_job.done():
            job, self._over_job = self._over_job, None
            kind = cuts_in(job.result(), " ".join(self._saying))
            if kind:
                self.hush()
                self._over.clear()
                self._recent.clear()
                if kind == "wait":
                    self._until = NO_SPEECH
                    self._wanted.set()
                else:
                    self.on_heard("Stop.")
        elif speech and not self._over_job and self._over_count >= 5:
            self._over_count = 0
            self._over_job = self.second.pool.submit(
                self.transcriber.text, np.concatenate(self._over))

    def _wake(self) -> None:
        self.hush()
        self._until = NO_SPEECH
        self._called = True
        self._said = None
        self._wanted.set()

    def _write_down(self, block: np.ndarray, segment: list[np.ndarray]) -> None:
        """Collect speech up to a pause, then pass on the words."""
        speech = self.detector.speech(block)
        self._quiet = 0 if speech else getattr(self, "_quiet", 0) + 1
        if speech or segment:
            segment.append(block)
        if segment and (self._quiet >= 8 or len(segment) > 250):
            sound = np.concatenate(segment)
            segment.clear()
            if len(sound) > RATE and (text := self.transcriber.text(sound).strip()):
                self.notes(text)

    def _reopen(self) -> None:
        if self._closing.is_set():
            return
        microphone = self.microphone
        try:
            microphone.stop()
            if microphone is not self.microphone:  # this took so long that it was replaced
                return
            self._asked = False
            if not self.busy_speaking:
                self._microphone("refresh")
            if self._lost and hasattr(microphone, "another_way"):
                microphone.another_way(self._lost)
            else:
                microphone.start()
        except Exception as error:  # still no microphone: try again in a few seconds
            self.problem = f"{type(error).__name__}: {error}"
        self._lost += 1
        if self._lost == 3:
            self.on_ears("lost")

    def _listen(self) -> None:
        """Collect one spoken request and hand it over as text."""
        self._set("listening")
        self.on_partial("")
        self.detector.reset()
        # "Hey Jarvis, open..." is often said in one breath
        sound, already = list(self._said or self._recent), bool(self._said)
        self._said = None
        for block in sound:
            self.detector.speech(block)
        began = last_partial = time.monotonic()
        spoke, heard, silent = False, 0.0, 0.0
        ahead, early, speech_end = Ahead(self.transcriber), None, 0
        if already:
            spoke, speech_end = True, len(sound)
        while not self._closing.is_set() and not self.muted:
            block = self._next()
            now = time.monotonic()
            if block is None:
                if now - began > self._until + LONGEST:
                    break
                continue
            sound.append(block)
            heard += len(block) / RATE
            self.on_level(min(1.0, float(np.sqrt(np.mean(block ** 2))) * 8))
            if self.detector.speech(block):
                spoke, silent, speech_end, early = True, 0.0, len(sound), None
            else:
                silent += len(block) / RATE
            if (words := ahead.take()) is not None:
                words = self.clean(words)
                if ahead.covers >= speech_end + 2:  # everything said so far, and the pause
                    early = words
                    if self.quick(early):
                        break
                else:
                    self.on_partial(words)
            if spoke and ahead.job is None:
                pause = silent >= 0.3 and early is None
                if pause or not silent and now - last_partial > 0.6 and ahead.took < 0.5:
                    last_partial = now
                    ahead.start(sound)
            more = early and HANGING.search(early)
            if spoke and silent > (HESITATION if more else PAUSE) or heard > LONGEST:
                break
            if not spoke and heard > self._until:
                break
        self._recent.clear()
        self.wake.reset()
        self.second.reset()
        if spoke and early is None and ahead.job and ahead.covers >= speech_end + 2:
            early = self.clean(ahead.take(wait=True))
        if spoke and early is None:
            early = self.clean(self.transcriber.text(np.concatenate(sound)))
        ahead.pool.shutdown(wait=False)
        text = (early or "").strip()
        self._called = False
        if text:
            if helper := getattr(self.microphone, "helper", ""):
                self.on_ears(helper)
            self._set("thinking")
            self.on_partial(text)
            self.on_heard(text)
        else:
            self._set("thinking" if self.working else "asleep")

    def clean(self, text: str) -> str:
        """Drop the wake word, however it was spelled, from the start."""
        names = "|".join(["jarvis", "jervis", "travis", "charvis", "bench ?mate", "benchmade"] + [
            re.escape(w.split()[-1]) for w in self.wake_words
        ])
        called = rf"^\W*(?:(?:hey|hay|hi|a|okay|ok)\W+)?(?:{names})\b\W*"
        if self._called:  # called while it was talking: what came before was its own voice
            text = re.sub(rf"^.*?\b(?:hey|hay|hi|okay|ok)\W+(?:{names})\b\W*", "", text,
                          flags=re.I)
        text = re.sub(called, "", text, flags=re.I)
        text = re.sub(r"^\W*hey\W*$", "", text, flags=re.I)
        # Cut off or misheard names, like "Harvest, what is...".
        first = re.match(r"\W*(?:(?:hey|hay|hi|a)\W+)?(\w+)\W*", text, re.I)
        if self._called and first and any(
            SequenceMatcher(None, first[1].lower(), w.split()[-1]).ratio() > 0.65
            for w in self.wake_words
        ):
            text = text[first.end():]
        return text[:1].upper() + text[1:]

    def _speak(self, mouth: int) -> None:
        while not self._closing.is_set():
            job = self._to_say.get()
            if job is None:
                return
            if mouth != self._mouth:  # another one took over
                self._to_say.put(job)
                return
            sentence, follow_up, number, sample = job

            def stale(number=number) -> bool:
                return (number != self._round or mouth != self._mouth
                        or self._closing.is_set())

            self._late, self._number, self._talking = time.monotonic() + 60, number, True
            self._saying.append(sentence)
            try:
                if sentence and not stale():
                    sound, rate = self.speaker.sound(sentence, sample)
                    if not stale():
                        self._late = time.monotonic() + len(sound) / rate + 5
                        self._set("speaking")
                        self.echo.play(sound, rate, self.microphone.blocks.qsize() * BLOCK)
                        self.loudspeaker.play(
                            sound, rate, stale, lambda v: self.on_level(min(1.0, v * 6))
                        )
            except Exception:  # no speakers: the words are on screen anyway
                pass
            if stale():
                self.echo.stop()
            if mouth != self._mouth:
                return
            self._talking = False
            if not self._to_say.empty() or self.state not in ("speaking", "thinking"):
                continue
            self._recent.clear()
            if follow_up and not stale():
                time.sleep(0.25)  # let the room go quiet, so it does not hear itself
                self.listen(FOLLOW_UP)
            else:
                self._set("thinking" if self.working else "asleep")


# How units are read aloud. Voices spell most of them out, or leave them out.
UNITS_ALOUD = {
    "kg/m³": "kilograms per cubic metre", "g/cm³": "grams per cubic centimetre",
    "m/s²": "metres per second squared", "N·mm": "newton millimetres", "N·cm": "newton centimetres",
    "N·m": "newton metres", "kg·cm": "kilogram centimetres", "N/mm": "newtons per millimetre",
    "N/m": "newtons per metre", "m/s": "metres per second", "km/h": "kilometres per hour",
    "mm/s": "millimetres per second", "rpm/V": "R P M per volt", "g/W": "grams per watt",
    "W/kg": "watts per kilogram", "mm²": "square millimetres", "cm²": "square centimetres",
    "m²": "square metres", "mm³": "cubic millimetres", "cm³": "cubic centimetres",
    "m³": "cubic metres", "mm⁴": "millimetres to the fourth", "GPa": "gigapascals",
    "MPa": "megapascals", "kPa": "kilopascals", "Pa": "pascals", "MΩ": "megaohms",
    "kΩ": "kiloohms", "mΩ": "milliohms", "Ω": "ohms", "mAh": "milliamp hours", "Wh": "watt hours",
    "Ah": "amp hours", "mA": "milliamps", "µA": "microamps", "µF": "microfarads",
    "nF": "nanofarads", "pF": "picofarads", "µH": "microhenries", "mH": "millihenries",
    "µs": "microseconds", "ms": "milliseconds", "MHz": "megahertz", "kHz": "kilohertz",
    "Hz": "hertz", "mV": "millivolts", "kV": "kilovolts", "kW": "kilowatts", "mW": "milliwatts",
    "µm": "micrometres", "mm": "millimetres", "cm": "centimetres", "km": "kilometres",
    "kg": "kilograms", "mg": "milligrams", "kN": "kilonewtons", "°C": "degrees", "AWG": "gauge",
    "V": "volts", "A": "amps", "W": "watts", "N": "newtons", "g": "grams", "m": "metres",
    "C": "C"}
_UNIT = re.compile(r"(?<=\d) ?(" + "|".join(
    re.escape(u) for u in sorted(UNITS_ALOUD, key=len, reverse=True)) + r")(?![\w²³⁴/·°])")


def _units_aloud(text: str) -> str:
    def word(m: re.Match) -> str:
        said = UNITS_ALOUD[m[1]]
        one = re.search(r"(?:^|[^\d.,])1$", text[:m.start()])
        if one and said != "gauge" and not said.startswith("R P M"):
            first, *rest = said.split(" ")
            many = rest and not first.endswith("s")  # newton metres, amp hours
            said = " ".join([first, *rest[:-1], rest[-1].removesuffix("s")]) if many else (
                " ".join([first.removesuffix("s") if first != "hertz" else first, *rest]))
        return f" {said}"
    text = _UNIT.sub(word, text)
    text = re.sub(r"\(([^()\s]{1,8})\)", lambda m: (
        f"in {UNITS_ALOUD[m[1]]}" if m[1] in UNITS_ALOUD else m[0]), text)
    text = re.sub(r"(?<=[\w²³⁴)])·(?=[\w(√])", " times ", text)
    text = re.sub(r"(?<=\d) x (?=\d)", " by ", text)
    return re.sub(r" ?± ?", " plus or minus ", text).replace("R²", "R squared")


def speakable(text: str, limit: int = 260) -> str:
    """What to say aloud for a written answer: short, without paths, links or symbols."""
    text = re.sub(r"\n\s*Sources\n.*", "", text, flags=re.S)
    text = re.sub(r"(?m)^Basis: .*$", "", text)  # to be read, not to be heard each time
    text = re.sub(r"(?m)^Not checked(?: in the document)?: .*$", "I have not checked all of "
                                                                 "these numbers.", text)
    text = re.sub(r"https?://(?:www\.)?([^/\s]+)\S*", r"\1", text)
    path = r"(?:(?<!\w)[A-Za-z]:(?=[\\/])|\\|(?<!\w)/)[^\n:*?\"<>|]*[\\/]([^\\/\n:*?\"<>|]+)"
    text = re.sub(path, r"\1", text)
    text = re.sub(r"\s*\[\d+\]", "", text)
    text = _units_aloud(re.sub(r"[*_`#>|]+", "", text))
    lines = [line.strip(" -\t") for line in text.splitlines() if line.strip(" -\t")]
    whole = " ".join(line if line[-1] in ".!?:," else line + "." for line in lines)
    if len(whole) <= limit:
        return whole
    short = ""
    for sentence in split_sentences(whole):
        if short and len(short) + len(sentence) > limit - 40:
            break
        short += sentence + " "
    # Not ending on "3." or "Raise it a little:"
    short = re.sub(r"(?<=[.!?])(?: \d+\.| [^.!?]*:)+$", "", short[:limit].strip())
    return short + " The rest is on screen."


def split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?:])\s+(?=\S)", text)
    out: list[str] = []
    for part in parts:
        while len(part) > 220:  # very long sentences would delay the first word
            cut = part.rfind(",", 40, 220)
            cut = cut + 1 if cut > 0 else (part.rfind(" ", 0, 220) if " " in part[:220] else 220)
            out.append(part[:cut].strip())
            part = part[cut:].strip()
        if part.strip():
            out.append(part.strip())
    return out
