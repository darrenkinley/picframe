import os
import signal
import ssl
import time
from picframe import controller
from picframe_my.directory_config import DirectoryConfig, TEXT_KEYS, parse_show_text


# has the same class name as upstream's so that private names, e.g. self.__model, refer to the same attributes
class Controller(controller.Controller):

    def __init__(self, model, viewer):
        super().__init__(model, viewer)
        self.__viewer.top_directory = model.top_directory
        self.__looping = False
        self.__stopped = False
        self.__directory_config = DirectoryConfig(model, viewer)

    def set_show_text(self, txt_key=None, val="ON"):
        if val is True:  # allow to be called with boolean from httpserver
            val = "ON"
        if txt_key is None:  # all off, until restored or one of them is turned on
            self.__viewer.hide_text = True
        else:
            if val == "ON" and self.__viewer.hide_text:  # just show this one
                self.__viewer.set_show_text()
                self.__viewer.hide_text = False
            self.__viewer.set_show_text(txt_key, val)
        for (side, pic) in enumerate(self.__model.get_current_pics()):
            if pic is not None:
                self.__viewer.reset_name_tm(pic, self.paused, side, self.__model.get_current_pics()[1] is not None)

    def restore_show_text(self):
        # end all off and show the text again. If fields were turned off one at a time use those in the config
        self.__viewer.hide_text = False
        if not any(self.text_is_on(key) for key in TEXT_KEYS):
            for key in TEXT_KEYS:
                if key in self.__model.get_viewer_config()['show_text'].lower():
                    self.__viewer.set_show_text(key, "ON")
        self.refresh_show_text()

    @property
    def show_text(self):
        """Text fields being shown, in order, separated by spaces. Empty if all are off"""
        return "" if self.__viewer.hide_text else " ".join(self.__viewer.get_text_fields())

    @show_text.setter
    def show_text(self, val):
        self.__viewer.set_text_fields(parse_show_text(val))  # raises ValueError if val has an unknown field
        self.__viewer.hide_text = False
        self.refresh_show_text()

    @property
    def current_folder(self):
        """Folder of the picture being shown, for the http interface"""
        return self.__viewer.get_folder_text(os.path.join(self.__directory_config.current, ""))

    @property
    def subdirectory(self):
        return self.__model.subdirectory

    @subdirectory.setter
    def subdirectory(self, dir):
        self.__model.subdirectory = dir
        self.__model.clear_block_changes()
        self.__directory_config.select(self.__model.selected_directory)
        self.__model.force_reload()
        if self.__viewer.is_video_playing():
            self.__viewer.stop_video()
        else:
            self.__next_tm = 0

    @property
    def shuffle(self):
        return self.__model.get_list_setting("shuffle", self.__directory_config.current)

    @shuffle.setter
    def shuffle(self, val: bool):
        self.__model.set_list_setting("shuffle", val, self.__directory_config.current)
        self.__model.force_reload()
        if self.__viewer.is_video_playing():
            self.__viewer.stop_video()
        else:
            self.__next_tm = 0
        if self.__mqtt_config['use_mqtt']:
            self.publish_state()

    @property
    def one_of_n(self):
        return self.__model.get_list_setting("one_of_n", self.__directory_config.current)

    @one_of_n.setter
    def one_of_n(self, val):
        self.__model.set_list_setting("one_of_n", val, self.__directory_config.current)
        if self.__viewer.is_video_playing():
            self.__viewer.stop_video()
        else:
            self.__next_tm = 0
        if self.__mqtt_config['use_mqtt']:
            self.publish_state()

    @property
    def location_filter(self):
        return self.__model.get_list_setting("location_filter", self.__directory_config.current)

    @location_filter.setter
    def location_filter(self, val):
        self.__model.set_list_setting("location_filter", val, self.__directory_config.current)
        if self.__viewer.is_video_playing():
            self.__viewer.stop_video()
        else:
            self.__next_tm = 0

    @property
    def tags_filter(self):
        return self.__model.get_list_setting("tags_filter", self.__directory_config.current)

    @tags_filter.setter
    def tags_filter(self, val):
        self.__model.set_list_setting("tags_filter", val, self.__directory_config.current)
        if self.__viewer.is_video_playing():
            self.__viewer.stop_video()
        else:
            self.__next_tm = 0

    def text_is_on(self, txt_key):
        return not self.__viewer.hide_text and self.__viewer.text_is_on(txt_key)

    def loop(self):
        # catch ctrl-c
        signal.signal(signal.SIGINT, self.__signal_handler)
        self.__looping = True
        try:
            self.__loop()
        finally:
            self.__looping = False

    def __loop(self):
        video_extended = False
        while self.keep_looping:
            time_delay = self.__model.time_delay
            fade_time = self.__model.fade_time

            tm = time.time()
            pics = None  # get_next_file returns a tuple of two in case paired portraits have been specified
            # wait for a playing video to finish before taking the next file, unless next or back was pressed
            if not self.paused and tm > self.__next_tm and not video_extended or self.__force_navigate:
                self.__next_tm = tm + self.__model.time_delay
                self.__force_navigate = False
                video_extended = False  # the viewer stops any video to show the new file
                pics = self.__model.get_next_file()
                if pics[0] is None:
                    self.__next_tm = 0  # skip this image file moved or otherwise not on db
                    pics = None  # signal slideshow_is_running not to load new image
                else:
                    self.__directory_config.enter(os.path.dirname(pics[0].fname))
                    time_delay = self.__model.time_delay  # might have been changed by entering the directory
                    fade_time = self.__model.fade_time
                    self.__next_tm = tm + time_delay
                    image_attr = {}
                    for key in self.__model.get_model_config()['image_attr']:
                        if key == 'PICFRAME GPS':
                            image_attr['latitude'] = pics[0].latitude
                            image_attr['longitude'] = pics[0].longitude
                        elif key == 'PICFRAME LOCATION':
                            image_attr['location'] = pics[0].location
                        else:
                            field_name = self.__model.EXIF_TO_FIELD[key]
                            image_attr[key] = pics[0].__dict__[field_name]  # TODO nicer using namedtuple for Pic
                    if self.__mqtt_config['use_mqtt']:
                        self.publish_state(pics[0].fname, image_attr)
            self.__model.pause_looping = self.__viewer.is_in_transition()
            (loop_running, skip_image, video_playing) = self.__viewer.slideshow_is_running(pics, time_delay, fade_time, self.__paused)
            if not loop_running:
                break
            if skip_image or (video_extended and not video_playing):
                self.__next_tm = 0
                video_extended = False
            if video_playing:
                video_extended = True
            self.__interface_peripherals.check_input()

    def stop(self):
        """Ends the loop. This can be called from any thread, or within the loop, so closing everything down is
        left until it's called again after the loop has ended, see start.main()"""
        self.keep_looping = False
        if self.__looping or self.__stopped:
            return
        self.__stopped = True
        steps = [self.__model.stop_image_chache,  # close db tidily (blocks till closed)
                 self.__viewer.slideshow_stop]  # do this last
        for interface in (self.__interface_http, self.__interface_mqtt, self.__interface_peripherals):
            if interface:
                steps.insert(0, interface.stop)
        for step in steps:
            try:
                step()
            except Exception as e:  # still do the others, otherwise threads left running prevent exit
                self.__logger.warning("Error while stopping: %s", e)

    def start(self):
        self.__viewer.slideshow_start()
        self.__directory_config.select(self.__model.selected_directory)
        from picframe.interface_peripherals import InterfacePeripherals
        self.__interface_peripherals = InterfacePeripherals(self.__model, self.__viewer, self)

        # start mqtt
        if self.__mqtt_config['use_mqtt']:
            from picframe_my import interface_mqtt
            try:
                self.__interface_mqtt = interface_mqtt.InterfaceMQTT(self, self.__mqtt_config)
            except Exception as e:
                self.__logger.error("Can't initialize MQTT: %s. Continuing without MQTT.", e)
                self.__interface_mqtt = None

        # start http server
        if self.__http_config['use_http']:
            from picframe import interface_http
            model_config = self.__model.get_model_config()
            self.__interface_http = interface_http.InterfaceHttp(
                                                                    self,
                                                                    self.__http_config['path'],
                                                                    model_config['pic_dir'],
                                                                    model_config['no_files_img'],
                                                                    self.__http_config['port'],
                                                                    self.__http_config['auth'],
                                                                    self.__http_config['username'],
                                                                    self.__http_config['password'],
                                                                )  # TODO: Implement TLS
            if self.__http_config['use_ssl']:
                self.__interface_http.socket = ssl.wrap_socket(
                                                self.__interface_http.socket,
                                                keyfile=self.__http_config['keyfile'],
                                                certfile=self.__http_config['certfile'],
                                                server_side=True)
