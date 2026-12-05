"""Upstream's video player, but fullscreen when it covers the whole screen. Otherwise a desktop such as GNOME keeps
the window below its top bar, so the video is lower than the picture and the top of the picture shows above it"""
import ctypes
import logging
import sdl2  # type: ignore
from picframe import video_player


class VideoPlayer(video_player.VideoPlayer):

    def setup(self):
        if not super().setup():
            return False
        # as pi3d does for the picture display
        bounds = sdl2.SDL_Rect()
        index = sdl2.SDL_GetWindowDisplayIndex(self.window)
        if (index >= 0 and sdl2.SDL_GetDisplayBounds(index, ctypes.byref(bounds)) == 0
                and (self.x, self.y, self.w, self.h) == (bounds.x, bounds.y, bounds.w, bounds.h)):
            sdl2.SDL_SetWindowFullscreen(self.window, sdl2.SDL_WINDOW_FULLSCREEN_DESKTOP)
        return True


def main():
    args = video_player.parse_args()
    logging.basicConfig(level=getattr(logging, args.log_level.upper(), logging.INFO))
    player = VideoPlayer(args.x, args.y, args.w, args.h, args.fit_display)
    if player.setup():
        player.run()


if __name__ == "__main__":
    main()
