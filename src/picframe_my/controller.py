import ssl
from picframe import controller


# has the same class name as upstream's so that private names, e.g. self.__model, refer to the same attributes
class Controller(controller.Controller):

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

    def start(self):
        self.__viewer.slideshow_start()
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
