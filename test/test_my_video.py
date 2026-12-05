import time
from unittest import mock
from picframe import viewer_display as upstream
from picframe_my import controller, video_streamer, viewer_display


def make_viewer(alpha, running=True, text=False, text_done=True):
    v = viewer_display.ViewerDisplay.__new__(viewer_display.ViewerDisplay)
    v._ViewerDisplay__textblocks = [mock.Mock() if text else None, None]
    v._ViewerDisplay__name_tm = time.time() + (-1 if text_done else 100)
    v._ViewerDisplay__video_path = "/p/a.mov"
    v._ViewerDisplay__alpha = alpha
    v._ViewerDisplay__video_streamer = None
    v._ViewerDisplay__display_x = v._ViewerDisplay__display_y = 0
    v._ViewerDisplay__display = mock.Mock(width=640, height=480)
    v._ViewerDisplay__video_fit_display = False
    result = (running, False, False)
    patch = mock.patch.object(upstream.ViewerDisplay, "slideshow_is_running", return_value=result)
    return v, patch


def test_video_starts_when_faded_in():
    v, patch = make_viewer(alpha=1.0)
    with patch, mock.patch.object(viewer_display, "VideoStreamer") as streamer:
        assert v.slideshow_is_running(None, 10.0, 2.0, False) == (True, False, True)
    streamer.assert_called_once_with(0, 0, 640, 480, "/p/a.mov", fit_display=False)
    assert v._ViewerDisplay__video_path is None


def test_video_waits_for_fade():
    v, patch = make_viewer(alpha=0.5)
    with patch, mock.patch.object(viewer_display, "VideoStreamer") as streamer:
        v.slideshow_is_running(None, 10.0, 2.0, False)
    streamer.assert_not_called()
    assert v._ViewerDisplay__video_path == "/p/a.mov"


def test_video_waits_for_text():
    v, patch = make_viewer(alpha=1.0, text=True, text_done=False)
    with patch, mock.patch.object(viewer_display, "VideoStreamer") as streamer:
        # reported as playing so the controller waits for it rather than moving on
        assert v.slideshow_is_running(None, 10.0, 2.0, False) == (True, False, True)
    streamer.assert_not_called()
    assert v._ViewerDisplay__video_path == "/p/a.mov"


def test_video_starts_after_text():
    v, patch = make_viewer(alpha=1.0, text=True, text_done=True)
    with patch, mock.patch.object(viewer_display, "VideoStreamer") as streamer:
        v.slideshow_is_running(None, 10.0, 2.0, False)
    streamer.assert_called_once()


def test_video_without_text_starts_without_waiting():
    v, patch = make_viewer(alpha=1.0, text=False, text_done=False)
    with patch, mock.patch.object(viewer_display, "VideoStreamer") as streamer:
        v.slideshow_is_running(None, 10.0, 2.0, False)
    streamer.assert_called_once()


def test_my_player_is_run():
    popen = mock.MagicMock()
    with mock.patch("subprocess.Popen", popen):
        video_streamer.VideoStreamer(0, 0, 640, 480)
    cmd = popen.call_args[0][0]
    assert cmd[1:3] == ["-m", "picframe_my.video_player"]
    assert cmd[3:7] == ["--x", "0", "--y", "0"]


def test_video_reuses_live_player():
    v, patch = make_viewer(alpha=1.0)
    player = v._ViewerDisplay__video_streamer = mock.Mock()
    player.player_alive.return_value = True
    with patch, mock.patch.object(viewer_display, "VideoStreamer") as streamer:
        v.slideshow_is_running(None, 10.0, 2.0, False)
    streamer.assert_not_called()
    player.play.assert_called_once_with("/p/a.mov")


def test_no_video_started_when_display_closed():
    v, patch = make_viewer(alpha=1.0, running=False)
    with patch, mock.patch.object(viewer_display, "VideoStreamer") as streamer:
        v.slideshow_is_running(None, 10.0, 2.0, False)
    streamer.assert_not_called()


def make_controller():
    model = mock.MagicMock(top_directory="/p", selected_directory="/p", time_delay=10.0, fade_time=2.0)
    model.get_mqtt_config.return_value = {"use_mqtt": False}
    model.get_model_config.return_value = {"image_attr": []}
    model.get_next_file.return_value = (mock.Mock(fname="/p/a.mov"), None)
    c = controller.Controller(model, mock.MagicMock())
    c._Controller__interface_peripherals = mock.Mock()
    c._Controller__directory_config = mock.Mock()
    c._Controller__paused = False
    c._Controller__force_navigate = False
    c._Controller__next_tm = 0
    return c


def run_loop(c, states, on_pass=None):
    """Runs the loop with the viewer saying whether a video is playing after each pass, returns whether
    each pass was given a new file"""
    states = iter(states)
    calls = []

    def running(pics, *args):
        calls.append(pics is not None)
        if on_pass:
            on_pass(len(calls))
        playing = next(states, None)
        if playing is None:
            c.keep_looping = False
            playing = False
        return (True, False, playing)
    c._Controller__viewer.slideshow_is_running = running
    c.loop()
    return calls


def test_next_file_waits_for_video_to_end():
    c = make_controller()

    def time_for_next(n):
        c._Controller__next_tm = 0
    calls = run_loop(c, [True, True, True, False, False], time_for_next)
    # new file on first pass, none while playing, then one when the video has ended
    assert calls[:5] == [True, False, False, False, True]


def test_next_pressed_during_video():
    c = make_controller()

    def press_next(n):
        if n == 2:
            c._Controller__force_navigate = True
    calls = run_loop(c, [True, True, False, False], press_next)
    # the new file isn't skipped as soon as it's shown because the video it replaced is no longer playing
    assert calls == [True, False, True, False, False]


def test_viewer_stops_video_for_new_file():
    v, _ = make_viewer(alpha=1.0)
    v._ViewerDisplay__video_path = None
    player = v._ViewerDisplay__video_streamer = mock.Mock()
    player.is_playing.return_value = True

    def upstream_running(self, pics, *args):
        player.stop.assert_called_once()  # before upstream would ignore pics because the video is playing
        return (True, False, False)
    with mock.patch.object(upstream.ViewerDisplay, "slideshow_is_running", upstream_running):
        v.slideshow_is_running((mock.Mock(fname="/p/b.jpg"), None), 10.0, 2.0, False)
    player.stop.assert_called_once()


def test_viewer_keeps_video_without_new_file():
    v, patch = make_viewer(alpha=1.0)
    v._ViewerDisplay__video_path = None
    player = v._ViewerDisplay__video_streamer = mock.Mock()
    player.is_playing.return_value = True
    with patch:
        v.slideshow_is_running(None, 10.0, 2.0, False)
        v.slideshow_is_running(pics=None)
    player.stop.assert_not_called()

