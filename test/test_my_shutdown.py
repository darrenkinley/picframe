from unittest import mock
import pytest
from picframe import viewer_display as upstream
from picframe_my import __main__, controller, viewer_display


def make_controller():
    model = mock.MagicMock(top_directory="/p", selected_directory="/p")
    model.get_mqtt_config.return_value = {"use_mqtt": False}
    c = controller.Controller(model, mock.MagicMock())
    c._Controller__interface_peripherals = mock.Mock()
    return c, model, c._Controller__viewer


def test_closed_display_draws_nothing():
    v = viewer_display.ViewerDisplay.__new__(viewer_display.ViewerDisplay)
    display = mock.Mock()
    running = display.loop_running = mock.Mock(return_value=False)

    def start(self):
        self._ViewerDisplay__display = display
    v._ViewerDisplay__tex_load = mock.Mock()
    v._ViewerDisplay__video_streamer = None
    with mock.patch.object(upstream.ViewerDisplay, "slideshow_start", start):
        v.slideshow_start()
    assert v.slideshow_is_running((mock.Mock(fname="a.jpg"), None)) == (False, False, False)
    running.assert_called_once()
    v._ViewerDisplay__tex_load.assert_not_called()


def test_stop_in_loop_waits_for_end():
    c, model, viewer = make_controller()

    def running(*args):
        c.stop()
        viewer.slideshow_stop.assert_not_called()
        return (True, False, False)
    viewer.slideshow_is_running = running
    c._Controller__force_navigate = False
    c._Controller__paused = True
    c.loop()
    c.stop()
    c.stop()
    viewer.slideshow_stop.assert_called_once()
    model.stop_image_chache.assert_called_once()


def test_stop_continues_after_error():
    c, model, viewer = make_controller()
    c._Controller__interface_peripherals.stop.side_effect = RuntimeError
    c.stop()
    viewer.slideshow_stop.assert_called_once()


def test_main_stops_after_error():
    with mock.patch("sys.argv", ["x"]), mock.patch.object(__main__, "model"), \
            mock.patch.object(__main__, "viewer_display"), mock.patch.object(__main__, "controller") as m:
        c = m.Controller.return_value
        c.loop.side_effect = RuntimeError
        with pytest.raises(RuntimeError):
            __main__.main()
        c.stop.assert_called_once()
