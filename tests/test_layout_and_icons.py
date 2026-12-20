"""Layouts copied from OCR results of real game screenshots (2000x1125)."""
from mom_narrator.icon_detector import IconMatch
from mom_narrator.ocr_engine import TextLine
from mom_narrator.row_text import build_block_text, build_row_text, insert_icon_name_into_text
from mom_narrator.text_layout import TextRow, find_dialog_layout

IMAGE_HEIGHT = 1125


def test_dialog_text_and_choice_buttons_are_separated():
    lines = [
        TextLine("165FPS", 1, 2, 31, 12),
        TextLine("The old man brushes himself off and tries to calm his", 716, 338, 1492, 374),
        TextLine('shaken composure. "You came just in time! Thank', 712, 376, 1456, 415),
        TextLine("you so much for saving me. The name is Eugene. We", 708, 409, 1497, 458),
        TextLine("spoke earlier today. I have heard noises from the yard,", 712, 451, 1495, 492),
        TextLine("but the door is locked! I think something bad is going", 711, 483, 1501, 535),
        TextLine("to happen.", 712, 526, 873, 570),
        TextLine('"Are you okay?"', 884, 621, 1114, 660),
        TextLine('"Where is Mr. Vanderbilt?"', 847, 716, 1187, 747),
        TextLine("Ignore him.", 912, 806, 1088, 853),
    ]
    layout = find_dialog_layout(lines, IMAGE_HEIGHT)
    assert len(layout.main_block.rows) == 6
    assert [block.rows[0].plain_text for block in layout.button_blocks] == [
        '"Are you okay?"', '"Where is Mr. Vanderbilt?"', "Ignore him.",
    ]


def test_side_panels_are_not_buttons():
    lines = [
        TextLine("The creature flies in low and slams into you as you try to get", 813, 31, 1698, 79),
        TextLine("away. Suffer 2 Damage", 990, 73, 1384, 113),
        TextLine("Continue", 1182, 211, 1327, 249),
        TextLine("Hunting Horror", 118, 312, 390, 350),
        TextLine("Attack", 195, 484, 321, 525),
    ]
    layout = find_dialog_layout(lines, IMAGE_HEIGHT)
    assert [block.rows[0].plain_text for block in layout.button_blocks] == ["Continue"]


def test_wordless_piece_after_an_icon_is_kept_but_stray_numbers_are_not():
    lines = [
        TextLine("You leap at the creature and hammer it with your fists (", 797, 33, 1598, 75),
        TextLine("; 2).", 1650, 33, 1709, 75),
        TextLine("If you pass, your beatdown seems to affect the beast; the", 844, 71, 1673, 112),
        TextLine("6", 85, 65, 120, 110),
    ]
    layout = find_dialog_layout(lines, IMAGE_HEIGHT)
    assert [segment.text for segment in layout.main_block.rows[0].segments][-1] == "; 2)."
    icon = IconMatch("Strength", 1607, 37, 1648, 70, 0.89)
    assert build_row_text(layout.main_block.rows[0], [icon]).endswith("fists (Strength; 2).")
    assert all("6" not in row.plain_text for row in layout.main_block.rows)


def test_icon_in_gap_between_segments_gets_name_and_parenthesis():
    row = TextRow([TextLine("Then suffer 2 Horror", 753, 610, 1069, 645), TextLine("negates).", 1118, 610, 1251, 651)])
    icon = IconMatch("Will", 1086, 612, 1112, 643, 0.99)
    assert build_row_text(row, [icon]) == "Then suffer 2 Horror (Will negates)."


def test_icon_junk_inside_text_is_replaced():
    assert insert_icon_name_into_text("away. Suffer 2 Damage (=", 23, "Agility") == "away. Suffer 2 Damage (Agility"
    assert insert_icon_name_into_text("roars back (; 2). If you", 12, "Will") == "roars back (Will; 2). If you"


def test_icon_between_parentheses_keeps_closing_punctuation():
    text = 'want me trusting you with this ( )."'
    assert insert_icon_name_into_text(text, 32, "Influence") == 'want me trusting you with this (Influence)."'
    assert insert_icon_name_into_text("with this (QD).", 12, "Influence") == "with this (Influence)."


def test_silent_icon_removes_its_junk_letter():
    text = "swings open into a lavish entryway. Place the Entry Hall N and"
    assert insert_icon_name_into_text(text, 57, "") == "swings open into a lavish entryway. Place the Entry Hall and"


def test_paragraph_after_a_blank_line_belongs_to_the_text_but_buttons_do_not():
    """Coordinates from a spell attack: "Then flip ..." is a second paragraph, "Continue" a button."""
    lines = [
        TextLine("as their power is unleashed; the monster suffers damage equal", 800, 145, 1709, 192),
        TextLine("to the Spell's damage. If you fail, your speech begins to trail off", 792, 180, 1719, 230),
        TextLine("and the words leave your mind.", 1017, 223, 1484, 262),
        TextLine("Then flip the Spell you attacked with.", 978, 295, 1530, 341),
        TextLine("Continue", 1181, 433, 1330, 480),
    ]
    layout = find_dialog_layout(lines, IMAGE_HEIGHT)
    assert [row.plain_text for row in layout.main_block.rows][-1] == "Then flip the Spell you attacked with."
    assert build_block_text(layout.main_block, [[]] * 4).endswith("your mind.\n\nThen flip the Spell you attacked with.")
    assert [block.rows[0].plain_text for block in layout.button_blocks] == ["Continue"]

def test_a_small_blank_line_still_starts_a_new_paragraph():
    """The blank line before "Then flip ..." can measure smaller in a live capture than in a screenshot."""
    lines = [
        TextLine("to the Spell's damage. If you fail, your speech begins to trail off", 792, 180, 1719, 230),
        TextLine("and the words leave your mind.", 1017, 223, 1484, 262),
        TextLine("Then flip the Spell you attacked with.", 978, 283, 1530, 329),
        TextLine("Continue", 1181, 433, 1330, 480),
    ]
    layout = find_dialog_layout(lines, IMAGE_HEIGHT)
    assert build_block_text(layout.main_block, [[]] * 3).endswith("your mind.\n\nThen flip the Spell you attacked with.")
