import subprocess
from unittest import mock
from picframe import video_streamer


class VideoStreamer(video_streamer.VideoStreamer):
    """Runs picframe_my's video player, which goes fullscreen like the picture display does"""

    def __init__(self, *args, **kwargs):
        popen = subprocess.Popen

        def my_player(cmd, *popen_args, **popen_kwargs):
            if len(cmd) > 1 and cmd[1].endswith("video_player.py"):  # leave others, e.g. ffprobe in another thread
                cmd = [cmd[0], "-m", "picframe_my.video_player"] + cmd[2:]
            return popen(cmd, *popen_args, **popen_kwargs)
        with mock.patch.object(video_streamer.subprocess, "Popen", my_player):
            super().__init__(*args, **kwargs)
