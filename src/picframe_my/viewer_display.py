import os
import time
import pi3d  # type: ignore
from picframe import viewer_display
from picframe.viewer_display import txt_to_bit
from picframe_my.video_streamer import VideoStreamer
from picframe_my.directory_config import TEXT_KEYS, is_inside


class DisplayClosed(Exception):
    pass


def parse_show_text(txt):
    """Returns list of the text fields in txt, in the order they first appear"""
    txt = txt.lower()
    return sorted((key for key in TEXT_KEYS if key in txt), key=txt.find)


# has the same class name as upstream's so that private names, e.g. self.__model, refer to the same attributes
class ViewerDisplay(viewer_display.ViewerDisplay):

    def __init__(self, config):
        super().__init__(config)
        self.set_text_fields(parse_show_text(config['show_text']))
        self.top_directory = None  # folder text is relative to this
        self.hide_text = False  # True to show no text, without changing which fields are turned on

    def set_text_fields(self, fields):
        """Turn on just these fields, shown in this order. Any turned on later are shown after them"""
        self.__text_order = list(fields) + [key for key in TEXT_KEYS if key not in fields]
        self.__show_text = sum(txt_to_bit(key) for key in fields)

    def get_text_fields(self):
        return [key for key in self.__text_order if self.text_is_on(key)]

    @property
    def text_state(self):
        """Which fields are on and the order of all of them, so they can be put back as they were"""
        return (self.__show_text, self.__text_order)

    @text_state.setter
    def text_state(self, val):
        (self.__show_text, self.__text_order) = val

    def get_matting_images(self):
        if self.__mat_images and self.__mat_images_tol > 0:
            return self.__mat_images_tol
        elif self.__mat_images:  # all images, tolerance is -1 or 0
            return 0
        else:
            return 1

    def get_folder_text(self, fname):
        """Path of the folder containing fname relative to top_directory, or just its name if it's not below that"""
        folder = os.path.normpath(os.path.dirname(fname))
        if self.top_directory is not None and folder != self.top_directory and is_inside(folder, self.top_directory):
            return os.path.relpath(folder, self.top_directory)
        return os.path.basename(folder)

    def __get_field_text(self, pic, field):
        """Text for field, None if pic doesn't have it"""
        if field == "title":
            return pic.title
        if field == "caption":
            return pic.caption
        if field == "name":
            return os.path.basename(pic.fname)
        if field == "date" and pic.exif_datetime > 0:
            return time.strftime(self.__show_text_fm, time.localtime(pic.exif_datetime))
        if field == "location" and pic.location is not None:
            location = pic.location
            # search for and remove substrings from the location text
            if self.__geo_suppress_list is not None:
                for part in self.__geo_suppress_list:
                    location = location.replace(part, "")
                # remove any redundant concatination strings once the substrings have been removed
                location = location.replace(" ,", "")
                # remove any trailing commas or spaces from the location
                location = location.strip(", ")
            return location  # TODO need to sanitize and check longer than 0 for real
        if field == "folder":
            return self.get_folder_text(pic.fname)
        return None

    def __make_text(self, pic, paused, side=0, pair=False):  # noqa: C901
        # if side 0 and pair False then this is a full width text and put into
        # __textblocks[0] otherwise it is half width and put into __textblocks[position]
        info_strings = []
        fields = [] if self.hide_text else self.get_text_fields()
        if pic is not None and (fields or paused):  # was SHOW_TEXT_TM > 0.0
            info_strings = [txt for txt in (self.__get_field_text(pic, field) for field in fields) if txt is not None]
            if paused:
                info_strings.append("PAUSED")
        final_string = " • ".join(info_strings)

        block = None
        if len(final_string) > 0:
            if side == 0 and not pair:
                c_rng = self.__display.width - self.__text_x_margin  # range for x loc from L to R justified
            else:
                c_rng = self.__display.width * 0.5 - self.__text_x_margin  # range for x loc from L to R justified
            opacity = int(255 * float(self.__text_opacity) * self.get_brightness())
            block = pi3d.FixedString(self.__font_file, final_string, shadow_radius=3, font_size=self.__show_text_sz,
                                     shader=self.__flat_shader, justify=self.__text_justify, width=c_rng,
                                     color=(255, 255, 255, opacity))
            adj_x = (c_rng - block.sprite.width) // 2  # half amount of space outside sprite
            if self.__text_justify == "L":
                adj_x *= -1
            elif self.__text_justify == "C":
                adj_x = 0
            if side == 0 and not pair:  # i.e. full width
                x = adj_x
            else:
                x = adj_x + int(self.__display.width * 0.25 * (-1.0 if side == 0 else 1.0))
            y = (block.sprite.height - self.__display.height + self.__show_text_sz) // 2 + self.__text_y_margin
            block.sprite.position(x, y, 0.1)
            block.sprite.set_alpha(0.0)
        if side == 0:
            self.__textblocks[1] = None
        self.__textblocks[side] = block

    def slideshow_start(self):
        super().slideshow_start()
        loop_running = self.__display.loop_running

        def check_running():
            if not loop_running():
                raise DisplayClosed
            return True
        self.__display.loop_running = check_running

    def slideshow_is_running(self, *args, **kwargs):
        pics = args[0] if args else kwargs.get("pics")
        if pics is not None and self.is_video_playing():
            # e.g. next or back pressed. Upstream ignores new pics while a video plays, so stop it first
            self.stop_video()
        try:
            result = super().slideshow_is_running(*args, **kwargs)
        except DisplayClosed:  # e.g. by escape key, so nothing can be loaded or drawn
            return (False, False, False)
        if not result[0] or self.__video_path is None:
            return result
        if self.__alpha >= 1.0 and (time.time() > self.__name_tm or all(b is None for b in self.__textblocks)):
            self.__start_video()
        # while the video waits for its text, say it's playing so the controller doesn't move on to the next file
        return (result[0], result[1], True)

    def __start_video(self):
        """Start the video once its first frame has faded in and the text over it has been shown, as the video
        covers the text. Upstream also won't start in the last 5s before the next slide, so a video never plays
        when time_delay <= fade_time + show_text_tm + 5"""
        if self.__video_streamer is None or not self.__video_streamer.player_alive():
            self.__video_streamer = VideoStreamer(
                self.__display_x, self.__display_y,
                self.__display.width, self.__display.height,
                self.__video_path, fit_display=self.__video_fit_display
            )
        else:
            self.__video_streamer.play(self.__video_path)
        self.__video_path = None
