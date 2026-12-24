"""Hearing and speaking, entirely on this laptop. No sound ever leaves it.

A tiny model listens for the wake word all the time, at a few percent of one processor core. Only
after it hears the wake word is speech turned into text, and only until you stop talking.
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

RATE = 16_000
BLOCK = 1600  # a tenth of a second
WAKE_WORDS = ("hey jarvis", "hey benchmate")
# The wake word model only decides at fixed moments, so listeners start at staggered times.
STAGGER = (0, 6400, 12800)
NO_SPEECH, PAUSE, LONGEST = 6.0, 0.75, 30.0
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
        made = self.tts.generate(text, settings)
        return np.asarray(made.samples, np.float32), made.sample_rate


class Microphone:
    """The real microphone. Tests use a stand-in with the same two methods."""

    def __init__(self):
        self.blocks: queue.Queue = queue.Queue(maxsize=100)
        self.stream = None
        self.device: int | None = None  # None is the one chosen in Windows
        self._left: list[int] | None = None  # others that were not tried yet

    def another(self) -> str:
        """The chosen microphone is silent: try the next one. "" after the last, and the chosen
        one is used again."""
        import sounddevice

        try:
            if self._left is None:
                usual = sounddevice.query_devices(kind="input")
                self._left = [
                    d["index"] for d in sounddevice.query_devices()
                    if d["max_input_channels"] > 0 and d["hostapi"] == usual["hostapi"]
                    and d["index"] != usual["index"]
                    and not re.search(r"stereo mix|loopback|mapper|what u hear", d["name"], re.I)]
            while self._left:
                self.device = self._left.pop(0)
                self.stop()
                self.blocks = queue.Queue(maxsize=100)  # nothing left over from the last one
                try:
                    self.start()
                except Exception:  # in use, or it only works in another format
                    continue
                return sounddevice.query_devices(self.device)["name"]
            self.device = None
            self.stop()
            self.start()
        except Exception:
            self.device = None
        return ""

    def start(self) -> None:
        import sounddevice

        blocks = self.blocks

        def arrived(data, frames, when, status):
            try:
                blocks.put_nowait(data[:, 0].copy())
            except queue.Full:
                pass
        self.stream = sounddevice.InputStream(
            samplerate=RATE, channels=1, blocksize=BLOCK, dtype="float32", callback=arrived,
            device=self.device,
        )
        self.stream.start()

    def stop(self) -> None:
        if self.stream:
            self.stream.close()
            self.stream = None


class Loudspeaker:
    def play(self, sound: np.ndarray, rate: int, stopped: Callable[[], bool],
             level: Callable[[float], None]) -> None:
        import sounddevice

        step = rate // 20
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
        self.on_ears, self.ears, self._other = on_ears, Ears(), ""
        self.wake_words = wake_words or list(WAKE_WORDS)
        self.wake = WakeWord(models / "wake", self.wake_words)
        self.detector = SpeechDetector(models / "speech" / "silero_vad.onnx")
        self.transcriber = Transcriber(models / "hearing")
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
        self._talking = False
        self._recent: deque = deque(maxlen=int(1.2 * RATE / BLOCK))
        self._called = False  # by the wake word, so what was heard starts with a name

    def start(self) -> None:
        self.microphone.start()
        for job in (self._hear, self._speak):
            threading.Thread(target=job, daemon=True, name=job.__name__.strip("_")).start()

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
    def busy_speaking(self) -> bool:
        return self._talking or not self._to_say.empty()

    def _set(self, state: str) -> None:
        if state != self.state:
            self.state = state
            self.on_state(state)

    def _next(self) -> np.ndarray | None:
        try:
            block = self.microphone.blocks.get(timeout=0.3)
        except queue.Empty:
            return None
        new = not self.ears.ever
        if self.ears.changed(block):
            if self.ears.deaf and (other := self._another()):
                self._other, self.ears = other, Ears(5)
            elif self.ears.deaf:
                self._other = ""
                self.on_ears("silent")
            else:
                self.on_ears("")
        elif new and self.ears.ever and self._other:
            self.on_ears(self._other)
        return block

    def _another(self) -> str:
        return self.microphone.another() if hasattr(self.microphone, "another") else ""

    def _hear(self) -> None:
        silent_since = time.monotonic()
        segment: list[np.ndarray] = []
        while not self._closing.is_set():
            block = self._next()
            if block is None:
                # After sleep, or when a headset is plugged in, the microphone goes quiet.
                if time.monotonic() - silent_since > 4:
                    self._reopen()
                    silent_since = time.monotonic()
                if not self._wanted.is_set():
                    continue
            else:
                silent_since = time.monotonic()
            if block is not None and self.notes and not self.muted and not self.busy_speaking:
                self._write_down(block, segment)
            if block is None:
                pass
            elif not self.muted:
                self._recent.append(block)
                if self.wake.heard(block) and self.on_wake():
                    self.hush()
                    self._until = NO_SPEECH
                    self._called = True
                    self._wanted.set()
            if self._wanted.is_set() and not self.busy_speaking:
                self._wanted.clear()
                if not self.muted:
                    self._listen()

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
        try:
            self.microphone.stop()
            self.microphone.start()
        except Exception:  # still no microphone: try again in a few seconds
            pass

    def _listen(self) -> None:
        """Collect one spoken request and hand it over as text."""
        self._set("listening")
        self.on_partial("")
        self.detector.reset()
        sound = list(self._recent)  # "Hey Jarvis, open..." is often said in one breath
        for block in sound:
            self.detector.speech(block)
        began = last_partial = time.monotonic()
        spoke, heard, silent = False, 0.0, 0.0
        ahead, early, speech_end = Ahead(self.transcriber), None, 0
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
            if (spoke and silent > PAUSE) or heard > LONGEST:
                break
            if not spoke and heard > self._until:
                break
        self._recent.clear()
        self.wake.reset()
        if spoke and early is None and ahead.job and ahead.covers >= speech_end + 2:
            early = self.clean(ahead.take(wait=True))
        if spoke and early is None:
            early = self.clean(self.transcriber.text(np.concatenate(sound)))
        ahead.pool.shutdown(wait=False)
        text = (early or "").strip()
        self._called = False
        if text:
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

    def _speak(self) -> None:
        while not self._closing.is_set():
            job = self._to_say.get()
            if job is None:
                return
            sentence, follow_up, number, sample = job

            def stale(number=number) -> bool:
                return number != self._round or self._closing.is_set()

            self._talking = True
            try:
                if sentence and not stale():
                    sound, rate = self.speaker.sound(sentence, sample)
                    if not stale():
                        self._set("speaking")
                        self.loudspeaker.play(
                            sound, rate, stale, lambda v: self.on_level(min(1.0, v * 6))
                        )
            except Exception:  # no speakers: the words are on screen anyway
                pass
            finally:
                self._talking = False
            if not self._to_say.empty() or self.state not in ("speaking", "thinking"):
                continue
            self._recent.clear()
            if follow_up and not stale():
                time.sleep(0.25)  # let the room go quiet, so it does not hear itself
                self.listen(FOLLOW_UP)
            else:
                self._set("thinking" if self.working else "asleep")


def speakable(text: str, limit: int = 260) -> str:
    """What to say aloud for a written answer: short, without paths, links or symbols."""
    text = re.sub(r"\n\s*Sources\n.*", "", text, flags=re.S)
    text = re.sub(r"https?://(?:www\.)?([^/\s]+)\S*", r"\1", text)
    path = r"(?:[A-Za-z]:|\\|(?<!\w)/)[^\n:*?\"<>|]*[\\/]([^\\/\n:*?\"<>|]+)"
    text = re.sub(path, r"\1", text)
    text = re.sub(r"\s*\[\d+\]", "", text)
    text = re.sub(r"[*_`#>|]+", "", text)
    lines = [line.strip(" -\t") for line in text.splitlines() if line.strip(" -\t")]
    whole = " ".join(line if line[-1] in ".!?:," else line + "." for line in lines)
    if len(whole) <= limit:
        return whole
    short = ""
    for sentence in split_sentences(whole):
        if short and len(short) + len(sentence) > limit - 40:
            break
        short += sentence + " "
    return short[:limit].strip() + " The rest is on screen."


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
