"""The hotkey state machine, with fake screen reading, speech and audio playback."""
import threading
import time

import pytest

from mom_narrator import reader_controller as controller_module
from mom_narrator.reader_controller import ReaderController, ReaderState
from mom_narrator.silence_trimmer import NO_TRIM, TRIM_ALL_SECONDS
from mom_narrator.speech_planner import CheckPart, ReadingMode, Speaker, SpeechSegment, Voice

SEGMENT_PLAY_SECONDS = 0.3


class FakePlayer:
    """Plays each sentence for a fixed time; records which sentence and voice started or finished."""

    def __init__(self):
        self.started = []
        self.finished = []
        self.trims = []
        self.edge_trims = []

    def play(self, audio, stop_event, leading=NO_TRIM, trailing=NO_TRIM, get_volume=lambda: 1.0):
        label = audio.snapshot().decode()
        self.started.append(label)
        self.trims.append((round(leading.trim_seconds, 3), round(trailing.trim_seconds, 3)))
        self.edge_trims.append((leading, trailing))
        was_stopped = stop_event.wait(SEGMENT_PLAY_SECONDS)
        if not was_stopped:
            self.finished.append(label)
        return not was_stopped


def wait_until(condition, timeout_seconds=5.0):
    deadline = time.monotonic() + timeout_seconds
    while not condition() and time.monotonic() < deadline:
        time.sleep(0.01)
    assert condition()


@pytest.fixture
def player(monkeypatch):
    fake_player = FakePlayer()
    monkeypatch.setattr(controller_module, "play_audio", fake_player.play)
    return fake_player


def make_controller(capture_count=None, segments=None):
    if segments is None:
        segments = [SpeechSegment(text, Speaker.NARRATOR) for text in ("one", "two", "three")]

    def capture():
        if capture_count is not None:
            capture_count.append(1)
        return list(segments)

    return ReaderController(capture, make_synthesize(), lambda status: None)


def make_synthesize():
    def synthesize(text, voice, audio):
        audio.append(f"{text}:{voice.value}".encode())
        audio.finish()

    return synthesize


def test_reads_all_sentences_then_goes_idle(player):
    controller = make_controller()
    controller.request_reading(ReadingMode.MALE)
    wait_until(lambda: controller.state == ReaderState.IDLE and len(player.finished) == 3)
    assert player.finished == ["one:male", "two:male", "three:male"]


def test_read_keys_do_nothing_while_reading(player):
    captures = []
    controller = make_controller(captures)
    controller.request_reading(ReadingMode.FEMALE)
    wait_until(lambda: player.started)
    controller.request_reading(ReadingMode.MALE)
    controller.request_reading(ReadingMode.AUTO)
    wait_until(lambda: controller.state == ReaderState.IDLE)
    assert len(captures) == 1
    assert all(audio.endswith(":female") for audio in player.started)


def test_pause_restarts_the_interrupted_sentence_and_other_key_changes_voice(player):
    controller = make_controller()
    controller.request_reading(ReadingMode.FEMALE)
    wait_until(lambda: player.finished == ["one:female"] and len(player.started) == 2)
    controller.toggle_pause()
    assert controller.state == ReaderState.PAUSED
    controller.request_reading(ReadingMode.MALE)
    wait_until(lambda: controller.state == ReaderState.IDLE)
    assert player.finished == ["one:female", "two:male", "three:male"]


def test_pause_key_resumes_in_the_same_voice(player):
    controller = make_controller()
    controller.request_reading(ReadingMode.FEMALE)
    wait_until(lambda: len(player.started) == 1)
    controller.toggle_pause()
    controller.toggle_pause()
    wait_until(lambda: controller.state == ReaderState.IDLE)
    assert player.finished == ["one:female", "two:female", "three:female"]


def test_stop_then_read_starts_from_the_beginning_with_a_new_capture(player):
    captures = []
    controller = make_controller(captures)
    controller.request_reading(ReadingMode.MALE)
    wait_until(lambda: len(player.started) == 2)
    controller.stop()
    assert controller.state == ReaderState.IDLE
    controller.request_reading(ReadingMode.MALE)
    wait_until(lambda: controller.state == ReaderState.IDLE and len(player.finished) == 4)
    assert len(captures) == 2
    assert player.finished[1:] == ["one:male", "two:male", "three:male"]


def test_preview_speaks_one_sample_in_the_chosen_voice(player):
    controller = make_controller()
    controller.preview_voice(Voice.FEMALE, "Sample.")
    wait_until(lambda: controller.state == ReaderState.IDLE and player.finished)
    assert player.finished == ["Sample.:female"]


def make_check_segments():
    return [
        SpeechSegment("intro", Speaker.NARRATOR),
        SpeechSegment("pass one", Speaker.NARRATOR, check_part=CheckPart.PASS),
        SpeechSegment("pass two", Speaker.NARRATOR, check_part=CheckPart.PASS),
        SpeechSegment("fail one", Speaker.NARRATOR, check_part=CheckPart.FAIL),
        SpeechSegment("flip", Speaker.NARRATOR, check_part=CheckPart.AFTER_CHECK, starts_paragraph=True),
        SpeechSegment("choice", Speaker.CHOICE),
    ]


def test_reading_stops_at_a_check_and_r_reads_the_pass_part_and_what_follows_the_check(player):
    controller = make_controller(segments=make_check_segments())
    controller.request_reading(ReadingMode.FEMALE)
    wait_until(lambda: controller.state == ReaderState.AWAITING_CHECK)
    assert player.finished == ["intro:female"]
    controller.request_reading(ReadingMode.AUTO)
    wait_until(lambda: controller.state == ReaderState.IDLE)
    assert player.finished == ["intro:female", "pass one:female", "pass two:female", "flip:female", "choice:female"]


def test_f_at_a_check_reads_the_fail_part_and_what_follows(player):
    controller = make_controller(segments=make_check_segments())
    controller.request_reading(ReadingMode.MALE)
    wait_until(lambda: controller.state == ReaderState.AWAITING_CHECK)
    controller.read_fail_part()
    wait_until(lambda: controller.state == ReaderState.IDLE)
    assert player.finished == ["intro:male", "fail one:male", "flip:male", "choice:male"]


def test_other_read_keys_and_f_do_nothing_outside_a_check(player):
    controller = make_controller(segments=make_check_segments())
    controller.read_fail_part()
    assert controller.state == ReaderState.IDLE
    controller.request_reading(ReadingMode.MALE)
    wait_until(lambda: controller.state == ReaderState.AWAITING_CHECK)
    controller.request_reading(ReadingMode.FEMALE)
    time.sleep(0.1)
    assert controller.state == ReaderState.AWAITING_CHECK
    controller.stop()
    assert controller.state == ReaderState.IDLE


def test_negative_sentence_pause_trims_silence_around_the_gap(player):
    segments = [SpeechSegment("one", Speaker.NARRATOR), SpeechSegment("two", Speaker.NARRATOR, -0.4)]
    controller = make_controller(segments=segments)
    controller.request_reading(ReadingMode.MALE)
    wait_until(lambda: controller.state == ReaderState.IDLE and len(player.finished) == 2)
    assert player.trims == [(0.0, 0.3), (0.1, 0.0)]


def test_r_key_uses_the_chosen_narrator_voice(player):
    segments = [SpeechSegment("one", Speaker.NARRATOR), SpeechSegment("quote", Speaker.QUOTE_MALE)]
    controller = ReaderController(lambda: list(segments), make_synthesize(), lambda status: None,
                                  get_auto_narrator_voice=lambda: Voice.FEMALE)
    controller.request_reading(ReadingMode.AUTO)
    wait_until(lambda: controller.state == ReaderState.IDLE and len(player.finished) == 2)
    assert player.finished == ["one:female", "quote:male"]


def test_pause_and_stop_do_nothing_when_idle(player):
    captures = []
    controller = make_controller(captures)
    controller.toggle_pause()
    controller.stop()
    time.sleep(0.1)
    assert controller.state == ReaderState.IDLE
    assert captures == []
    assert player.started == []


def test_comma_gap_is_cut_down_to_the_comma_pause(player):
    segments = [SpeechSegment("to the ground,", Speaker.NARRATOR),
                SpeechSegment("dead.", Speaker.NARRATOR, shorten_gap_to_seconds=0.2)]
    controller = make_controller(segments=segments)
    controller.request_reading(ReadingMode.MALE)
    wait_until(lambda: controller.state == ReaderState.IDLE and len(player.finished) == 2)
    (first_leading, first_trailing), (second_leading, second_trailing) = player.edge_trims
    assert (first_leading, second_trailing) == (NO_TRIM, NO_TRIM)
    assert first_trailing.trim_seconds == second_leading.trim_seconds == TRIM_ALL_SECONDS
    assert (first_trailing.keep_seconds, second_leading.keep_seconds) == (pytest.approx(0.15), pytest.approx(0.05))

def test_shift_r_at_a_check_reads_both_parts_and_what_follows(player):
    controller = make_controller(segments=make_check_segments())
    controller.read_both_check_parts()
    assert controller.state == ReaderState.IDLE
    controller.request_reading(ReadingMode.MALE)
    wait_until(lambda: controller.state == ReaderState.AWAITING_CHECK)
    controller.read_both_check_parts()
    wait_until(lambda: controller.state == ReaderState.IDLE)
    assert player.finished == ["intro:male", "pass one:male", "pass two:male", "fail one:male", "flip:male",
                               "choice:male"]


def test_auto_read_text_replaces_an_unanswered_check_but_not_a_reading(player):
    controller = make_controller(segments=make_check_segments())
    controller.request_reading(ReadingMode.MALE)
    wait_until(lambda: controller.state == ReaderState.AWAITING_CHECK)
    assert not controller.is_busy
    new_segments = [SpeechSegment(text, Speaker.NARRATOR) for text in ("new one", "new two")]
    controller.read_new_text(new_segments)
    wait_until(lambda: controller.state == ReaderState.READING)
    assert controller.is_busy
    controller.read_new_text([SpeechSegment("ignored", Speaker.NARRATOR)])
    wait_until(lambda: controller.state == ReaderState.IDLE)
    assert player.finished[-2:] == ["new one:male", "new two:male"]
    assert "ignored:male" not in player.started


def make_recording_synthesize(synthesized_texts, release_event=None):
    """Records each text when its synthesis starts; waits for release_event first if one is given."""
    def synthesize(text, voice, audio):
        synthesized_texts.append(text)
        if release_event is not None:
            release_event.wait(5)
        audio.append(f"{text}:{voice.value}".encode())
        audio.finish()

    return synthesize


def narrator_segments(*texts):
    return [SpeechSegment(text, Speaker.NARRATOR) for text in texts]


def test_audio_prepared_for_auto_read_is_used_when_the_text_is_read(player):
    synthesized_texts = []
    controller = ReaderController(lambda: [], make_recording_synthesize(synthesized_texts), lambda status: None)
    controller.prepare_audio(narrator_segments("one", "two"))
    wait_until(lambda: synthesized_texts == ["one", "two"])
    controller.read_new_text(narrator_segments("one", "two", "three"))
    wait_until(lambda: controller.state == ReaderState.IDLE and len(player.finished) == 3)
    assert synthesized_texts == ["one", "two", "three"]
    assert player.finished == ["one:male", "two:male", "three:male"]


def test_audio_prepared_for_text_that_changed_does_not_hold_up_the_new_text(player):
    synthesized_texts = []
    release_event = threading.Event()
    controller = ReaderController(lambda: [], make_recording_synthesize(synthesized_texts, release_event),
                                  lambda status: None)
    controller.prepare_audio(narrator_segments("half drawn one", "half drawn two"))
    wait_until(lambda: synthesized_texts == ["half drawn one"])
    controller.prepare_audio(narrator_segments("finished text"))
    release_event.set()
    controller.read_new_text(narrator_segments("finished text"))
    wait_until(lambda: controller.state == ReaderState.IDLE and len(player.finished) == 1)
    assert synthesized_texts == ["half drawn one", "finished text"]
    assert player.finished == ["finished text:male"]


def test_preview_after_a_voice_change_makes_the_sentence_again_with_the_new_voice(player):
    synthesized_texts = []
    voice_settings = {"male voice": "first voice"}
    controller = ReaderController(lambda: [], make_recording_synthesize(synthesized_texts), lambda status: None,
                                  get_voice_settings=lambda: voice_settings["male voice"])
    controller.preview_voice(Voice.MALE, "sample")
    wait_until(lambda: controller.state == ReaderState.IDLE and len(player.finished) == 1)
    voice_settings["male voice"] = "second voice"
    controller.preview_voice(Voice.MALE, "sample")
    wait_until(lambda: controller.state == ReaderState.IDLE and len(player.finished) == 2)
    assert synthesized_texts == ["sample", "sample"]


def make_controller_with_buttons(segments, buttons, statuses):
    return ReaderController(lambda: list(segments), make_synthesize(), statuses.append,
                            capture_button_segments=lambda: [SpeechSegment(text, Speaker.CHOICE) for text in buttons],
                            describe_check_keys=lambda: "R = pass")


def test_the_buttons_key_reads_only_the_buttons_and_does_nothing_while_reading(player):
    controller = make_controller_with_buttons([SpeechSegment("one", Speaker.NARRATOR)], ["Lift it."], [])
    controller.request_reading(ReadingMode.MALE)
    wait_until(lambda: player.started)
    controller.read_buttons()
    wait_until(lambda: controller.state == ReaderState.IDLE)
    assert player.finished == ["one:male"]
    controller.read_buttons()
    wait_until(lambda: controller.state == ReaderState.IDLE and len(player.finished) == 2)
    assert player.finished[1] == "Lift it.:male"


@pytest.mark.parametrize("buttons, spoken_buttons", [(["Lift it."], ["Lift it.:male"]), ([], [])])
def test_a_check_still_waits_after_its_buttons_were_read(player, buttons, spoken_buttons):
    statuses = []
    controller = make_controller_with_buttons(make_check_segments(), buttons, statuses)
    controller.request_reading(ReadingMode.FEMALE)
    wait_until(lambda: controller.state == ReaderState.AWAITING_CHECK)
    controller.read_buttons()
    wait_until(lambda: controller.state == ReaderState.AWAITING_CHECK)
    assert statuses[-1] == "Pass/fail check: R = pass"
    controller.read_fail_part()
    wait_until(lambda: controller.state == ReaderState.IDLE)
    assert player.finished == ["intro:female", *spoken_buttons, "fail one:female", "flip:female", "choice:female"]


def test_stopping_while_buttons_are_read_also_ends_the_waiting_check(player):
    controller = make_controller_with_buttons(make_check_segments(), ["Lift it."], [])
    controller.request_reading(ReadingMode.MALE)
    wait_until(lambda: controller.state == ReaderState.AWAITING_CHECK)
    controller.read_buttons()
    wait_until(lambda: len(player.started) == 2)
    controller.stop()
    time.sleep(0.1)
    assert controller.state == ReaderState.IDLE
