import json
from picframe import interface_mqtt


# has the same class name as upstream's so that private names, e.g. self.__model, refer to the same attributes
class InterfaceMQTT(interface_mqtt.InterfaceMQTT):

    def __initialize_client(self):
        super().__initialize_client()
        publish = self.__client.publish
        state_topic = "homeassistant/sensor/" + self.__device_id + "/state"

        def publish_with_extras(topic, payload=None, *args, **kwargs):
            if topic == state_topic:
                payload = json.dumps({**json.loads(payload), "one_of_n": self.__controller.one_of_n})
            return publish(topic, payload, *args, **kwargs)
        self.__client.publish = publish_with_extras

    def __on_connect(self, client, userdata, flags, reason_code, properties=None):
        super().__on_connect(client, userdata, flags, reason_code, properties)
        if reason_code == 0:
            available_topic = "homeassistant/switch/" + self.__device_id + "/available"
            self.__setup_number(client, "one_of_n", 0, 1000, 1, "mdi:dice-multiple", available_topic)

    def __on_message(self, client, userdata, message):
        if message.topic != self.__device_id + "/one_of_n":
            super().__on_message(client, userdata, message)
            return
        msg = message.payload.decode("utf-8")
        self.__logger.info("Received one_of_n: %s", msg)
        try:
            self.__controller.one_of_n = float(msg)
        except (ValueError, OverflowError):
            self.__logger.warning("Invalid value for one_of_n: %s", msg)
