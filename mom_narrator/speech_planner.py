"""Splits screen text into sentences to speak, and decides who speaks each one."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Iterable, List, Optional

from .number_words import spell_out_years_and_ranges
from .screen_text import ScreenText
from .text_corrections import SKILL_NAMES
from .text_layout import PARAGRAPH_BREAK


class Voice(Enum):
    FEMALE = "female"
    MALE = "male"


class ReadingMode(Enum):
    FEMALE = "female"
    MALE = "male"
    AUTO = "auto"


class Speaker(Enum):
    NARRATOR = "narrator"
    QUOTE_MALE = "quote_male"
    QUOTE_FEMALE = "quote_female"
    # A quote whose speaker's gender the text does not say: read in the narrator's voice.
    QUOTE_UNKNOWN = "quote_unknown"
    CHOICE = "choice"


class CheckPart(Enum):
    """Which outcome of a pass/fail check ("If you pass, ...", "If you fail, ...") a sentence belongs to."""
    NONE = "none"
    PASS = "pass"
    FAIL = "fail"
    # A paragraph after the fail part ("Then flip the Spell you attacked with."): read after either outcome.
    AFTER_CHECK = "after_check"


@dataclass
class SpeechSegment:
    text: str
    speaker: Speaker
    # Negative values shorten the natural silence between sentences instead of adding a pause.
    pause_before_seconds: float = 0.0
    check_part: CheckPart = CheckPart.NONE
    # Set for the clause after a comma: the silence before it is cut down to about this long.
    shorten_gap_to_seconds: Optional[float] = None
    # The first sentence after a blank line in the dialog text.
    starts_paragraph: bool = False


@dataclass
class SpeechOptions:
    should_read_placement: bool = False
    ignored_button_labels: List[str] = field(default_factory=list)
    button_pause_seconds: float = 0.5
    sentence_pause_seconds: float = 0.0
    # 0 leaves commas to the voice; above 0, a comma before a short ending gets a pause of about this much silence.
    comma_pause_seconds: float = 0.0
    should_stop_on_checks: bool = False


@dataclass
class _TextPart:
    text: str
    is_quote: bool


OPENING_QUOTES = {'"', "\u201c"}
CLOSING_QUOTES = {'"', "\u201d"}
ABBREVIATIONS = {"mr", "mrs", "ms", "dr", "st", "prof", "jr", "sr", "mt", "no", "vs"}
# A sentence ends after . ! or ?, and after a semicolon, which gets the same pause as a full stop. The
# semicolon in a skill test such as "(Will; 2)" is not an end. A sentence also ends before a capitalised
# "If you pass/fail" (OCR sometimes loses the end of the sentence before it, and the pass/fail check must
# still start its own sentence), and before a skill test in parentheses.
SENTENCE_END_PATTERN = re.compile(
    r"(?<=[.!?])\s+"
    r"|(?<=;)\s+(?!\w{1,2}\s*\))"
    r"|\s+(?=If\s+(?:\w+\s+){1,3}?(?:pass|fail)(?:s|es)?\b)"
    rf"|\s+(?=\((?:{SKILL_NAMES})\b)"
)
# The comma before a short ending of a sentence gets a pause ("to the ground, dead."); a pause before a
# longer clause ("final fate, the old man in the kitchen ...") sounds broken.
LAST_COMMA_PATTERN = re.compile(r",\s+(?=[^,]*$)")
MAXIMUM_WORDS_AFTER_PAUSED_COMMA = 2
# Added to the voice's own pause after "...", where the speaker hesitates.
ELLIPSIS = "..."
ELLIPSIS_PAUSE_SECONDS = 0.5
PLACEMENT_SENTENCE_PATTERN = re.compile(r"^\W*(then\s+)?place\s", re.IGNORECASE)
# Placing an item is read even when placement is not: "Place the Knife Common Item as indicated."
ITEM_PLACEMENT_PATTERN = re.compile(r"\bitems?\b", re.IGNORECASE)
# The rules reminder that follows every item placement; read only with "Read placement" on.
ITEM_PICK_UP_REMINDER_PATTERN = re.compile(r"^\W*an investigator can pick up an item\b", re.IGNORECASE)
# "If you pass, ...", "If he passes ...", "If the investigator fails, ...".
CHECK_PASS_PATTERN = re.compile(r"^\W*if\s+(\w+\s+){1,3}?pass(es)?\b", re.IGNORECASE)
CHECK_FAIL_PATTERN = re.compile(r"^\W*if\s+(\w+\s+){1,3}?fails?\b", re.IGNORECASE)
WORD_PATTERN = re.compile(r"[A-Za-z]+")
# Some voices skip a "+" before a number: "(Lore +1)" must be heard as "Lore plus 1".
PLUS_BEFORE_NUMBER_PATTERN = re.compile(r"\+\s*(?=\d)")
MALE_WORDS = {
    "he", "him", "his", "himself", "man", "men", "boy", "gentleman", "butler", "mr", "sir",
    "father", "brother", "husband", "king", "lord", "uncle", "son", "priest", "monk", "nephew",
}
# A short quote that the sentence carries on after, without speech punctuation, is a name or a label, such as
# a plaque marked "Library" or "W.C.", not someone speaking: it is read as part of the sentence.
MAXIMUM_LABEL_QUOTE_WORDS = 3
SPEECH_ONLY_PUNCTUATION = ("!", "?", ",")
SENTENCE_CONTINUES_PATTERN = re.compile(r"^(?:[a-z]|[.;:,)])")
NO_SPACE_BEFORE_PATTERN = re.compile(r"^[.;:,!?)]")
FEMALE_WORDS = {
    "she", "her", "hers", "herself", "woman", "women", "girl", "lady", "mrs", "miss", "ms",
    "maid", "mother", "sister", "wife", "queen", "aunt", "daughter", "madam", "niece", "nun",
}


def split_into_quote_parts(text: str) -> List[_TextPart]:
    parts: List[_TextPart] = []
    current_characters: List[str] = []
    is_inside_quote = False
    for character in text:
        is_quote_boundary = (character in CLOSING_QUOTES) if is_inside_quote else (character in OPENING_QUOTES)
        if is_quote_boundary:
            parts.append(_TextPart("".join(current_characters).strip(), is_inside_quote))
            current_characters = []
            is_inside_quote = not is_inside_quote
        else:
            current_characters.append(character)
    parts.append(_TextPart("".join(current_characters).strip(), is_inside_quote))
    for part in parts:
        if part.is_quote:
            # OCR sometimes reads an opening quote as "' (quote plus apostrophe).
            part.text = part.text.lstrip("'\u2018 ")
    return _merge_label_quotes([part for part in parts if part.text])


def is_label_quote(quote_text: str, text_after: str) -> bool:
    is_short = len(quote_text.split()) <= MAXIMUM_LABEL_QUOTE_WORDS
    has_speech_punctuation = any(mark in quote_text for mark in SPEECH_ONLY_PUNCTUATION)
    return is_short and not has_speech_punctuation and SENTENCE_CONTINUES_PATTERN.match(text_after) is not None


def _join_narration(text: str, piece: str) -> str:
    if not text:
        return piece
    separator = "" if NO_SPACE_BEFORE_PATTERN.match(piece) else " "
    return text + separator + piece


def _merge_label_quotes(parts: List[_TextPart]) -> List[_TextPart]:
    """Puts label quotes back into the narration around them, with their quote marks."""
    merged: List[_TextPart] = []
    for index, part in enumerate(parts):
        text_after = parts[index + 1].text if index + 1 < len(parts) else ""
        is_label = part.is_quote and is_label_quote(part.text, text_after)
        if part.is_quote and not is_label:
            merged.append(part)
        else:
            piece = f'"{part.text}"' if is_label else part.text
            if merged and not merged[-1].is_quote:
                merged[-1].text = _join_narration(merged[-1].text, piece)
            else:
                merged.append(_TextPart(piece, is_quote=False))
    return merged


def _ends_with_abbreviation(sentence: str) -> bool:
    words = WORD_PATTERN.findall(sentence)
    return sentence.endswith(".") and bool(words) and words[-1].lower() in ABBREVIATIONS


def split_into_sentences(text: str) -> List[str]:
    sentences: List[str] = []
    for piece in SENTENCE_END_PATTERN.split(text.strip()):
        if sentences and _ends_with_abbreviation(sentences[-1]):
            sentences[-1] = sentences[-1] + " " + piece
        elif piece:
            sentences.append(piece)
    return sentences


def is_placement_sentence(sentence: str) -> bool:
    is_placement_instruction = PLACEMENT_SENTENCE_PATTERN.match(sentence) is not None
    return is_placement_instruction or ITEM_PICK_UP_REMINDER_PATTERN.match(sentence) is not None


def is_item_placement_sentence(sentence: str) -> bool:
    is_placement_instruction = PLACEMENT_SENTENCE_PATTERN.match(sentence) is not None
    return is_placement_instruction and ITEM_PLACEMENT_PATTERN.search(sentence) is not None


def detect_first_gender(text: str) -> Optional[Voice]:
    for word in WORD_PATTERN.findall(text):
        lowered_word = word.lower()
        if lowered_word in MALE_WORDS:
            return Voice.MALE
        if lowered_word in FEMALE_WORDS:
            return Voice.FEMALE
    return None


def _first_gender_in_sentences(sentences: Iterable[str]) -> Optional[Voice]:
    return next((gender for gender in map(detect_first_gender, sentences) if gender is not None), None)


def find_quote_speaker_gender(parts: List[_TextPart], quote_index: int) -> Optional[Voice]:
    """The subject of the narration just before a quote is usually its speaker ("The old man ...")."""
    narration_before = [part.text for part in parts[:quote_index] if not part.is_quote]
    sentences_before_nearest_first = [
        sentence for text in reversed(narration_before) for sentence in reversed(split_into_sentences(text))
    ]
    gender = _first_gender_in_sentences(sentences_before_nearest_first)
    if gender is not None:
        return gender
    narration_after = [part.text for part in parts[quote_index + 1:] if not part.is_quote]
    return _first_gender_in_sentences(sentence for text in narration_after for sentence in split_into_sentences(text))


def _speaker_for_part(parts: List[_TextPart], part_index: int) -> Speaker:
    if not parts[part_index].is_quote:
        return Speaker.NARRATOR
    gender = find_quote_speaker_gender(parts, part_index)
    if gender is None:
        return Speaker.QUOTE_UNKNOWN
    return Speaker.QUOTE_FEMALE if gender == Voice.FEMALE else Speaker.QUOTE_MALE


def _has_words(sentence: str) -> bool:
    return WORD_PATTERN.search(sentence) is not None


def split_off_short_ending(sentence: str) -> List[str]:
    """Splits at the last comma when only a short ending follows it: "to the ground, dead." ("1,000" has no
    space after its comma and stays whole)."""
    pieces = LAST_COMMA_PATTERN.split(sentence)
    has_short_ending = len(pieces) == 2 and len(WORD_PATTERN.findall(pieces[1])) <= MAXIMUM_WORDS_AFTER_PAUSED_COMMA
    return [pieces[0] + ",", pieces[1]] if has_short_ending else [sentence]


def _is_skipped_sentence(sentence: str, options: SpeechOptions) -> bool:
    is_skipped_placement = (not options.should_read_placement and is_placement_sentence(sentence)
                            and not is_item_placement_sentence(sentence))
    return is_skipped_placement or not _has_words(sentence)


def _segments_for_sentence(sentence: str, speaker: Speaker, is_first: bool,
                           options: SpeechOptions) -> List[SpeechSegment]:
    """Two segments when a comma before a short ending gets its own pause, otherwise one for the sentence."""
    clauses = split_off_short_ending(sentence) if options.comma_pause_seconds > 0 else [sentence]
    first_pause = 0.0 if is_first else options.sentence_pause_seconds
    segments = [SpeechSegment(clauses[0], speaker, first_pause)]
    segments.extend(
        SpeechSegment(clause, speaker, shorten_gap_to_seconds=options.comma_pause_seconds) for clause in clauses[1:]
    )
    return segments


def plan_main_text_segments(main_text: str, options: SpeechOptions) -> List[SpeechSegment]:
    parts = split_into_quote_parts(main_text)
    segments: List[SpeechSegment] = []
    for part_index, part in enumerate(parts):
        speaker = _speaker_for_part(parts, part_index)
        for paragraph_index, paragraph in enumerate(part.text.split(PARAGRAPH_BREAK)):
            paragraph_segments = _plan_paragraph_segments(paragraph, speaker, not segments, options)
            if paragraph_segments and paragraph_index > 0:
                paragraph_segments[0].starts_paragraph = True
            segments.extend(paragraph_segments)
    return segments


def _plan_paragraph_segments(paragraph: str, speaker: Speaker, is_start_of_text: bool,
                             options: SpeechOptions) -> List[SpeechSegment]:
    segments: List[SpeechSegment] = []
    for sentence in split_into_sentences(paragraph):
        if not _is_skipped_sentence(sentence, options):
            is_first = is_start_of_text and not segments
            segments.extend(_segments_for_sentence(sentence, speaker, is_first, options))
    return segments


def _check_part_starting_at(sentence: str) -> Optional[CheckPart]:
    if CHECK_PASS_PATTERN.match(sentence):
        return CheckPart.PASS
    if CHECK_FAIL_PATTERN.match(sentence):
        return CheckPart.FAIL
    return None


def mark_check_parts(segments: List[SpeechSegment]) -> None:
    """Marks the sentences of the pass part and the fail part. Only a check with a pass part is marked."""
    # Only a whole sentence can start a part, not the clause after a comma.
    starts = [
        _check_part_starting_at(segment.text) if segment.shorten_gap_to_seconds is None else None
        for segment in segments
    ]
    if CheckPart.PASS not in starts:
        return
    current_part = CheckPart.NONE
    for segment, start in zip(segments, starts):
        is_fail_before_pass = start == CheckPart.FAIL and current_part == CheckPart.NONE
        is_paragraph_after_fail = start is None and current_part == CheckPart.FAIL and segment.starts_paragraph
        if start is not None and not is_fail_before_pass:
            current_part = start
        elif is_paragraph_after_fail:
            current_part = CheckPart.AFTER_CHECK
        segment.check_part = current_part


def add_ellipsis_pauses(segments: List[SpeechSegment]) -> None:
    for segment, next_segment in zip(segments, segments[1:]):
        if segment.text.endswith(ELLIPSIS):
            # A negative pause would trim away the silence that is wanted here.
            next_segment.pause_before_seconds = max(0.0, next_segment.pause_before_seconds) + ELLIPSIS_PAUSE_SECONDS


def normalize_button_label(label: str) -> str:
    return re.sub(r"[^a-z ]", "", label.lower()).strip()


def _contains_quote(text: str) -> bool:
    return any(character in OPENING_QUOTES or character in CLOSING_QUOTES for character in text)


def is_conversation(screen_text: ScreenText) -> bool:
    """Choices are read only when talking to someone: then the text or a choice has quoted speech.
    Other choices, such as monster attack outcomes or an item's "Read." button, have no quotes."""
    return _contains_quote(screen_text.main_text) or any(_contains_quote(label) for label in screen_text.button_labels)


def plan_button_segments(button_labels: List[str], ignored_button_labels: Iterable[str],
                         pause_seconds: float) -> List[SpeechSegment]:
    ignored_labels = {normalize_button_label(label) for label in ignored_button_labels}
    segments = []
    for label in button_labels:
        spoken_label = label.strip().strip('"\u201c\u201d').strip()
        if normalize_button_label(label) not in ignored_labels and _has_words(spoken_label):
            segments.append(SpeechSegment(spoken_label, Speaker.CHOICE, pause_seconds))
    return segments


def spell_out_plus_signs(text: str) -> str:
    return PLUS_BEFORE_NUMBER_PATTERN.sub("plus ", text)


def plan_speech(screen_text: ScreenText, options: SpeechOptions) -> List[SpeechSegment]:
    spoken_text = spell_out_years_and_ranges(spell_out_plus_signs(screen_text.main_text))
    main_segments = plan_main_text_segments(spoken_text, options)
    add_ellipsis_pauses(main_segments)
    if options.should_stop_on_checks:
        mark_check_parts(main_segments)
    if not is_conversation(screen_text):
        return main_segments
    return main_segments + plan_button_segments(
        screen_text.button_labels, options.ignored_button_labels, options.button_pause_seconds,
    )


def resolve_voice(segment: SpeechSegment, mode: ReadingMode, narrator_voice: Voice = Voice.MALE) -> Voice:
    """narrator_voice is the auto mode's (R key's) voice for everything except quotes with a known speaker."""
    if mode == ReadingMode.FEMALE:
        return Voice.FEMALE
    if mode == ReadingMode.MALE:
        return Voice.MALE
    if segment.speaker == Speaker.QUOTE_FEMALE:
        return Voice.FEMALE
    if segment.speaker == Speaker.QUOTE_MALE:
        return Voice.MALE
    return narrator_voice
