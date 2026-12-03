import json
from unittest.mock import MagicMock, patch
import pytest
from picframe_my.interface_mqtt import InterfaceMQTT

CONFIG = {"device_id": "pf", "device_url": "", "server": "home", "port": 1883, "login": "", "password": "", "tls": None}


@pytest.fixture
def setup():
    controller = MagicMock(time_delay=5, fade_time=2, brightness=0.8, matting_images=0.5, location_filter="",
                           tags_filter="", date_from=0, date_to=1, one_of_n=7)
    controller.get_directory_list.return_value = ("d", ["d"])
    controller.get_number_of_files.return_value = 3
    with patch("paho.mqtt.client.Client") as client_class:
        client_class.return_value.connect.return_value = 0
        publish = client_class.return_value.publish
        yield InterfaceMQTT(controller, CONFIG), controller, client_class.return_value, publish


def test_state_has_one_of_n(setup):
    interface, _, _, publish = setup
    interface.publish_state("a.jpg", {})
    sent = [c for c in publish.call_args_list if c.args[0] == "homeassistant/sensor/pf/state"]
    assert len(sent) == 1
    payload = json.loads(sent[0].args[1])
    assert (payload["one_of_n"], payload["time_delay"]) == (7, 5)
    assert sent[0].kwargs == {"qos": 0, "retain": False}


def test_connect_sets_up_number(setup):
    interface, _, client, publish = setup
    interface._InterfaceMQTT__on_connect(client, None, None, 0, None)
    assert any(c.args[0] == "homeassistant/number/pf_one_of_n/config" for c in publish.call_args_list)
    client.subscribe.assert_any_call("pf/one_of_n", qos=0)
    client.subscribe.reset_mock()
    interface._InterfaceMQTT__on_connect(client, None, None, 5, None)
    client.subscribe.assert_not_called()


def test_messages(setup):
    _, controller, client, _ = setup
    for topic, payload in (("one_of_n", b"4"), ("one_of_n", b"rubbish"), ("time_delay", b"30")):
        message = MagicMock(payload=payload)
        message.topic = "pf/" + topic
        client.on_message(client, None, message)
    assert (controller.one_of_n, controller.time_delay) == (4.0, 30.0)
