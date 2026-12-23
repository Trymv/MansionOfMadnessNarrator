from mom_narrator.screen_capture import keep_visible_part

SCREEN = {"left": 0, "top": 0, "width": 1920, "height": 1080}


def make_region(left, top, width, height):
    return {"left": left, "top": top, "width": width, "height": height}


def test_only_the_part_of_the_window_on_the_screen_is_captured():
    assert keep_visible_part(make_region(2, 40, 1920, 1080), SCREEN) == make_region(2, 40, 1918, 1040)
    assert keep_visible_part(make_region(-100, -20, 800, 600), SCREEN) == make_region(0, 0, 700, 580)
    assert keep_visible_part(make_region(10, 10, 800, 600), SCREEN) == make_region(10, 10, 800, 600)


def test_a_window_outside_the_screen_gives_the_whole_screen():
    assert keep_visible_part(make_region(5000, 0, 800, 600), SCREEN) == SCREEN
