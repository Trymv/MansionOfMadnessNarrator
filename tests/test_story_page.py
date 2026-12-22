"""A scenario's ending page: left-aligned text beside a picture that can hold text of its own."""
from mom_narrator.ocr_engine import TextLine
from mom_narrator.screen_text import find_story_page_layout
from mom_narrator.text_layout import find_dialog_layout

IMAGE_WIDTH = 2000
IMAGE_HEIGHT = 1125
PAGE_LINES = [
    TextLine("that Arkham can look forward to another year of", 930, 430, 1553, 464),
    TextLine("prosperity.", 928, 466, 1067, 502),
    TextLine("The wrong people take note of your unseemly interest in", 925, 527, 1652, 562),
    TextLine("the affairs of the Order of the Silver Twilight, and soon all", 928, 560, 1672, 597),
    TextLine("lucrative opportunities dry up for you in Arkham. You", 928, 595, 1625, 632),
]
# The newspaper in the picture, close enough to the page's lines to be put on the same rows.
PICTURE_LINES = [
    TextLine("Wanted", 604, 512, 795, 575),
    TextLine("Classifieds", 700, 466, 830, 500),
    TextLine("CONTRACTMA", 640, 562, 830, 610),
]
THE_END_BUTTON = TextLine("The End", 1217, 680, 1398, 730)


def find_layout(lines):
    return find_story_page_layout(lines, find_dialog_layout(lines, IMAGE_HEIGHT), IMAGE_WIDTH, IMAGE_HEIGHT)


def test_text_in_the_picture_does_not_hide_a_story_page_or_get_into_its_text():
    layout = find_layout(PICTURE_LINES + PAGE_LINES + [THE_END_BUTTON])
    assert [row.plain_text for row in layout.main_block.rows] == [line.text for line in PAGE_LINES]


def test_a_dialog_in_the_middle_of_the_screen_is_not_a_story_page():
    dialog_lines = [
        TextLine("The banker wipes blood from his lips with a sneer.", 547, 375, 1458, 414),
        TextLine("plans of the Order of the Silver", 533, 411, 930, 456),
        TextLine("Twilight cannot be stopped. We", 940, 411, 1470, 456),
        TextLine("control more power than", 528, 450, 930, 493),
        TextLine("anything you can imagine.", 940, 450, 1470, 493),
        TextLine("the air turns frigid, and the", 536, 487, 930, 530),
        TextLine("banker disappears with a last laugh.", 940, 487, 1464, 530),
    ]
    assert find_layout(dialog_lines) is None
