import os
import signal
import ssl
import time
from picframe import controller
from picframe_my.directory_config import DirectoryConfig


# has the same class name as upstream's so that private names, e.g. self.__model, refer to the same attributes
class Controller(controller.Controller):

    def __init__(self, model, viewer):
        super().__init__(model, viewer)
        self.__directory_config = DirectoryConfig(model, viewer)

    @property
    def subdirectory(self):
        return self.__model.subdirectory

    @subdirectory.setter
    def subdirectory(self, dir):
        self.__model.subdirectory = dir
        self.__directory_config.select(self.__model.selected_directory)
        self.__model.force_reload()
        if self.__viewer.is_video_playing():
            self.__viewer.stop_video()
        else:
            self.__next_tm = 0

    @property
    def one_of_n(self):
        return self.__model.one_of_n

    @one_of_n.setter
    def one_of_n(self, val):
        self.__model.one_of_n = val
        if self.__viewer.is_video_playing():
            self.__viewer.stop_video()
        else:
            self.__next_tm = 0
        if self.__mqtt_config['use_mqtt']:
            self.publish_state()

    def loop(self):  # TODO exit loop gracefully and call image_cache.stop()
        # catch ctrl-c
        signal.signal(signal.SIGINT, self.__signal_handler)

        video_extended = False
        while self.keep_looping:
            time_delay = self.__model.time_delay
            fade_time = self.__model.fade_time

            tm = time.time()
            pics = None  # get_next_file returns a tuple of two in case paired portraits have been specified
            if not self.paused and tm > self.__next_tm or self.__force_navigate:
                self.__next_tm = tm + self.__model.time_delay
                self.__force_navigate = False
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
