import math

import pytest
from PIL import Image, ImageChops

from type_simulator.reel import ReelConfig, render_reel
from type_simulator.reel.mascot import (
    CANVAS,
    HEIGHT_RATIO,
    PIVOT_Y,
    Mascot,
    Pose,
    Stop,
    body_box,
    choose_spot,
    draw_penguin,
)
from type_simulator.reel.render_shell import ShellRenderer
from type_simulator.reel.shell import parse_shell_highlight

from .test_shell import THEME, plan_of, step

SIZE = (540, 960)


# --------------------------------------------------------------------------- #
# the drawing
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("mood", ["note", "happy", "shock"])
@pytest.mark.parametrize(
    "flippers, lean, feet",
    [
        ((-72, -108), 0, (0, 0)),  # arms down
        ((90, 90), 12, (1, 0)),  # both straight up, leaning
        ((0, 180), -12, (0, 1)),  # both straight out, leaning the other way
        ((-90, -90), 0, (1, 1)),
    ],
)
def test_every_pose_fits_inside_its_canvas(mood, flippers, lean, feet):
    pose = Pose(
        lean=lean,
        right=flippers[0],
        left=flippers[1],
        right_foot=feet[0],
        left_foot=feet[1],
        mood=mood,
    )
    sprite = draw_penguin(100, pose)
    assert sprite.mode == "RGBA"
    assert sprite.size == (round(100 * CANVAS),) * 2
    left, top, right, bottom = sprite.getchannel("A").getbbox()
    assert left > 0 and top > 0 and right < sprite.width and bottom < sprite.height


def test_the_feet_stand_on_the_pivot_and_the_corners_are_transparent():
    sprite = draw_penguin(200)
    feet_y = round(sprite.height * PIVOT_Y)
    alpha = sprite.getchannel("A")
    assert alpha.getpixel((0, 0)) == 0
    assert alpha.getpixel((sprite.width - 1, sprite.height - 1)) == 0
    assert alpha.getpixel((sprite.width // 2, feet_y - 60)) == 255  # the belly
    bottom = alpha.getbbox()[3]
    assert abs(bottom - feet_y) <= 0.06 * 200  # the feet end at the pivot


def test_moods_change_the_face():
    faces = {
        mood: draw_penguin(100, Pose(mood=mood)).tobytes()
        for mood in ("note", "happy", "shock")
    }
    assert len(set(faces.values())) == 3
    assert draw_penguin(100, Pose(blink=True)).tobytes() != faces["note"]


# --------------------------------------------------------------------------- #
# choosing where to stand
# --------------------------------------------------------------------------- #
AREA = (0.0, 0.0, 400.0, 600.0)
CELL = (10.0, 20.0)


def test_the_spot_stays_inside_the_area_and_off_the_ink():
    height = 100
    wall = ((0.0, 0.0, 200.0, 600.0), 2.0)  # the whole left half is busy
    x, y = choose_spot(height, AREA, [wall], CELL)
    left, top, right, bottom = body_box(x, y, height)
    assert left >= 0 and right <= 400 and top >= 0 and bottom <= 600
    assert left >= 200  # stands on the free half


def test_the_spot_is_close_enough_to_point_at_the_target():
    height = 100
    target = (20.0, 300.0, 120.0, 320.0)
    x, y = choose_spot(height, AREA, [(target, 12.0)], CELL, target=target)
    box = body_box(x, y, height)
    gap_x = max(target[0] - box[2], box[0] - target[2], 0)
    gap_y = max(target[1] - box[3], box[1] - target[3], 0)
    assert math.hypot(gap_x, gap_y) <= 1.0 * height
    assert not (
        box[0] < target[2]
        and box[2] > target[0]
        and box[1] < target[3]
        and box[3] > target[1]
    )


def test_the_home_spot_prefers_the_bottom():
    x, y = choose_spot(100, AREA, [], CELL, prefer=(200.0, 600.0))
    assert abs(x - 200) <= 2 * CELL[0] and abs(y - 600) <= CELL[1]


# --------------------------------------------------------------------------- #
# the animation
# --------------------------------------------------------------------------- #
def test_it_hops_between_stops_and_stays_put_in_between():
    target = (300.0, 100.0, 380.0, 120.0)
    mascot = Mascot(
        80, [Stop(0.0, 100.0, 500.0), Stop(3.0, 300.0, 250.0, target, mood="bad")]
    )
    x0, y0, _ = mascot.state(0.0)
    assert x0 == 100.0 and 500 - 0.07 * 80 - 1 <= y0 <= 500
    x1, y1, _ = mascot.state(3.5)
    assert x1 == 300.0 and 250 - 0.07 * 80 - 1 <= y1 <= 250
    x_mid, _, pose = mascot.state((mascot.depart[1] + mascot.arrive[1]) / 2)
    assert 100.0 < x_mid < 300.0
    assert pose.mood == "note"  # no face while travelling
    assert 2.8 <= mascot.arrive[1] <= 3.0  # it lands just before its cue
    assert pose.lift > 0  # off the ground, its shadow left behind on it
    assert mascot.depart[1] >= mascot.arrive[0] + 0.25


def test_it_dances_on_the_spot_and_points_with_the_nearer_flipper():
    target = (60.0, 100.0, 140.0, 120.0)
    mascot = Mascot(80, [Stop(0.0, 400.0, 500.0), Stop(1.0, 200.0, 220.0, target)])
    poses = {mascot.state(t)[2] for t in (0.0, 0.25, 0.5, 0.75)}
    assert len(poses) > 1  # it moves
    _, _, pose = mascot.state(4.0)
    # the target is up and to the left: the left flipper aims at it
    assert 90 < pose.left % 360 < 180
    assert pose.look[0] < 0 < pose.look[1]


def test_it_only_points_at_things_within_reach():
    far = (10.0, 10.0, 60.0, 30.0)
    mascot = Mascot(60, [Stop(0.0, 400.0, 900.0), Stop(1.0, 400.0, 900.0, far)])
    pose = mascot.state(4.0)[2]
    # neither flipper is raised toward it
    assert math.sin(math.radians(pose.right)) < 0.3
    assert math.sin(math.radians(pose.left)) < 0.3
    assert pose.look != (0.0, 0.0)  # still looks at it


def test_it_stops_pointing_when_the_highlight_is_gone():
    target = (100.0, 100.0, 180.0, 120.0)
    mascot = Mascot(
        80, [Stop(0.0, 400.0, 500.0), Stop(1.0, 200.0, 200.0, target, until=3.0)]
    )
    assert mascot.state(2.5)[2].look[1] > 0.3  # up at the highlight
    assert abs(mascot.state(3.5)[2].look[1]) < 1e-3  # back to its dance


def test_it_is_in_the_air_when_the_video_opens_and_lands_on_the_beat():
    mascot = Mascot(80, [Stop(0.0, 100.0, 500.0)])
    assert mascot.state(0.0)[2].lift > 0.2
    assert mascot.state(0.25)[2].lift == 0.0
    assert mascot.state(0.32)[2].squash < 0.95  # the landing flattens it


def test_each_mood_has_its_own_reaction():
    def at(mood, t=1.6):
        target = (300.0, 100.0, 380.0, 120.0)
        return Mascot(
            80, [Stop(0.0, 100.0, 500.0), Stop(1.0, 300.0, 250.0, target, mood=mood)]
        ).state(t)[2]

    assert at("good").mood == "happy" and at("good").mark > 0.5
    assert at("bad").mood == "shock" and at("bad").beak > 0.3
    assert at("ask").mood == "ask" and at("ask").mark > 0.5
    assert at("note").mood == "note" and abs(at("note").tilt) > 3
    assert at("bad", 1.0).mood == "note"  # not before the highlight is there


def test_nothing_jumps_from_one_frame_to_the_next():
    stops = [
        Stop(0.0, 500.0, 1500.0),
        Stop(1.2, 300.0, 500.0, (400.0, 380.0, 560.0, 430.0)),
        Stop(3.2, 700.0, 900.0, (300.0, 950.0, 500.0, 1000.0), mood="good"),
        Stop(6.0, 400.0, 1200.0, (100.0, 1050.0, 200.0, 1100.0), 8.0, "bad"),
        Stop(18.0, 600.0, 1300.0, (50.0, 1400.0, 900.0, 1450.0), mood="ask"),
    ]
    mascot = Mascot(173, stops)
    # the most each number may change in 1/240 s (a quarter of a frame at 60 fps)
    limits = dict(lift=0.03, squash=0.05, lean=1.5, tilt=1.0, turn=7.0, sway=6.0)
    limits.update(right=12.0, left=12.0, right_foot=0.15, left_foot=0.15)
    limits.update(blink=0.2, wink=0.2, beak=0.12, brow=0.12, mark=0.2)
    before = None
    for i in range(int(22 * 240)):
        x, y, pose = mascot.state(i / 240)
        now = dict(x=x / 173, y=y / 173, lx=pose.look[0], ly=pose.look[1])
        now.update({name: getattr(pose, name) for name in limits})
        if before:
            for name, value in now.items():
                step = abs(value - before[name])
                if name in ("turn", "right", "left"):
                    step = min(step % 360, 360 - step % 360)
                assert step <= limits.get(name, 0.1), (name, i / 240, step)
        before = now


def test_a_mascot_needs_a_first_stop():
    with pytest.raises(ValueError):
        Mascot(80, [])


def test_the_pose_depends_on_time_only():
    mascot = Mascot(
        80, [Stop(0.0, 100.0, 500.0), Stop(2.0, 300.0, 250.0, (300, 100, 380, 120))]
    )
    assert mascot.state(1.7) == mascot.state(1.7)
    assert mascot.state(7.3) == mascot.state(7.3)


# --------------------------------------------------------------------------- #
# in the terminal renderer
# --------------------------------------------------------------------------- #
def renderers(**kw):
    steps = [
        step("cat a.c", "int main() {\n  return 0;\n}\n"),
        step("echo hi", "hi there\n"),
    ]
    hls = [
        parse_shell_highlight("1:(return 0)|note|result"),
        parse_shell_highlight("2:(hi) there|good|yes"),
        parse_shell_highlight("2:(there)$|bad|"),
    ]
    story = plan_of(
        steps,
        highlights=hls,
        ask="Why?",
        preroll=1,
        cues={
            "cmd2": 1.5,
            "hl1": 3.0,
            "hl2": 6.0,
            "hl3": 8.5,
            "ask": 11.0,
            "end": 13.0,
        },
    )
    args = (THEME, SIZE, story, hls, 2)
    common = dict(ask="Why?", title="A *big* claim", mono_path=None, **kw)
    return (
        ShellRenderer(*args, mascot="penguin", **common),
        ShellRenderer(*args, **common),
    )


def test_without_the_option_there_is_no_mascot():
    with_penguin, bare = renderers()
    assert bare.mascot_name is None
    bare.frame(4.0)
    assert bare._mascot is None
    assert ImageChops.difference(with_penguin.frame(4.0), bare.frame(4.0)).getbbox()


def test_it_opens_in_the_bottom_half_and_is_already_moving():
    with_penguin, bare = renderers()
    first = with_penguin.frame(0.0)
    x, y, _ = with_penguin._mascot.state(0.0)
    assert y > SIZE[1] * 0.5
    assert ImageChops.difference(first, bare.frame(0.0)).getbbox()
    assert ImageChops.difference(first, with_penguin.frame(0.25)).getbbox()


def test_it_only_paints_its_own_sprite():
    with_penguin, bare = renderers()
    with_penguin.frame(0.0)
    side = round(with_penguin._mascot.height * CANVAS)
    for t in (0.0, 2.0, 3.4, 7.0, 9.0, 12.0):
        x, y, _ = with_penguin._mascot.state(t)
        changed = ImageChops.difference(with_penguin.frame(t), bare.frame(t)).getbbox()
        assert changed is not None
        left = x - side / 2
        top = y - side * PIVOT_Y
        assert changed[0] >= left - 1 and changed[2] <= left + side + 1
        assert changed[1] >= top - 1 and changed[3] <= top + side + 1


def test_it_stands_next_to_each_highlight_without_covering_it():
    with_penguin, _ = renderers()
    with_penguin.frame(0.0)
    mascot = with_penguin._mascot
    area_bottom = SIZE[1] * 0.80
    for hl, start in zip(with_penguin.highlights, with_penguin.story.highlight_at):
        t = start + 0.8
        x, y, _ = mascot.state(t)
        target = with_penguin._target_rect(hl, t)
        box = body_box(x, y, mascot.height)
        overlaps = (
            box[0] < target[2]
            and box[2] > target[0]
            and box[1] < target[3]
            and box[3] > target[1]
        )
        assert not overlaps
        gap = math.hypot(
            max(target[0] - box[2], box[0] - target[2], 0),
            max(target[1] - box[3], box[1] - target[3], 0),
        )
        assert gap <= 3 * mascot.height
        assert y <= area_bottom and 0 < x < SIZE[0]


def test_it_has_arrived_when_the_highlight_appears():
    with_penguin, _ = renderers()
    with_penguin.frame(0.0)
    mascot = with_penguin._mascot
    for k, start in enumerate(sorted(with_penguin.story.highlight_at), 1):
        assert mascot.arrive[k] <= start + 0.2


def test_it_does_not_cover_the_closing_question_or_the_title():
    with_penguin, bare = renderers()
    with_penguin.frame(0.0)
    for t in (3.5, 7.0, 9.5):
        x, y, _ = with_penguin._mascot.state(t)
        box = body_box(x, y, with_penguin._mascot.height)
        for left, top, right, bottom in with_penguin._captions:
            assert not (
                box[0] < right and box[2] > left and box[1] < bottom and box[3] > top
            )


def test_the_penguin_is_a_tenth_of_the_screen_or_less():
    assert 0.05 <= HEIGHT_RATIO <= 0.12


# --------------------------------------------------------------------------- #
# the option
# --------------------------------------------------------------------------- #
def test_the_option_needs_the_terminal_style(tmp_path):
    cfg = ReelConfig(
        output=tmp_path / "frame.png",
        script="print(1)",
        style="modern",
        mascot="penguin",
        preview=True,
        size=(270, 480),
        run=False,
    )
    with pytest.raises(ValueError, match="--mascot needs --style terminal"):
        render_reel(cfg)


def test_a_terminal_preview_with_the_mascot(tmp_path):
    (tmp_path / "hello.txt").write_text("hello\n")
    session = tmp_path / "session.sh"
    session.write_text("cat hello.txt\necho done\n")
    plain, penguin = tmp_path / "plain.png", tmp_path / "penguin.png"
    for out, mascot in ((plain, None), (penguin, "penguin")):
        render_reel(
            ReelConfig(
                output=out,
                script=session.read_text(),
                script_path=session,
                style="terminal",
                size=(540, 960),
                preview=True,
                preroll=1,
                highlights=("1:(hello)|good|here",),
                mascot=mascot,
                seed=1,
            )
        )
    with Image.open(plain) as a, Image.open(penguin) as b:
        assert a.size == b.size == (540, 960)
        assert ImageChops.difference(a, b).getbbox()


def test_the_command_line_option():
    from src.parser import TypeSimulatorParser

    args = TypeSimulatorParser().parse_args(["--mode", "reel", "--mascot", "penguin"])
    assert args.mascot == "penguin"
    assert TypeSimulatorParser().parse_args(["--mode", "reel"]).mascot is None
    with pytest.raises(SystemExit):
        TypeSimulatorParser().parse_args(["--mode", "reel", "--mascot", "cat"])
