import os
import tempfile
import unittest
from unittest import mock

import yaml
from picframe import model as upstream_model
from picframe_my import image_cache, model, viewer_display
from picframe_my.controller import Controller
from picframe_my.viewer_display import ViewerDisplay

BASE = {'time_delay': 200.0, 'fade_time': 10.0, 'shuffle': True, 'one_of_n': 0,
        'location_filter': '', 'tags_filter': 'base'}


class TestDirectoryConfig(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pics = os.path.join(tmp.name, "pics")
        for name in ("a", "b", "c"):
            os.makedirs(os.path.join(self.pics, name))
        conf = {s: {} for s in ('viewer', 'mqtt', 'http', 'peripherals')}
        conf['model'] = dict(BASE, pic_dir=self.pics, db_file=os.path.join(tmp.name, "db"))
        self.config_file = os.path.join(tmp.name, "c.yaml")
        with open(self.config_file, "w") as f:
            yaml.safe_dump(conf, f)

    def make(self):
        with mock.patch.object(upstream_model.image_cache, "ImageCache"), \
                mock.patch.object(upstream_model.geo_reverse, "GeoReverse"):
            self.model = model.Model(self.config_file)
        self.viewer = ViewerDisplay(dict(self.model.get_viewer_config()))
        return Controller(self.model, self.viewer)

    def write(self, name, text):
        with open(os.path.join(self.pics, name, ".picframe_config"), "w") as f:
            f.write(text)

    def state(self):
        s = {k: getattr(self.model, k) for k in BASE}
        s['mat'] = self.viewer.get_matting_images()
        s['clock'] = self.viewer.clock_is_on
        s['text'] = [k for k in ("title", "caption", "name", "date", "location", "folder")
                     if self.viewer.text_is_on(k)]
        return s

    def test_all_settings_applied_and_restored(self):
        self.write("a", "time_delay: 30\nfade_time: 3\nshuffle: False\none_of_n: 4\nlocation_filter: Paris\n"
                        "tags_filter: ''\nmat_images: False\nshow_clock: True\nshow_text: name date\n")
        c = self.make()
        before = self.state()
        c.subdirectory = "a"
        self.assertEqual(self.state(), {
            'time_delay': 30.0, 'fade_time': 3.0, 'shuffle': False, 'one_of_n': 4, 'location_filter': 'Paris',
            'tags_filter': '', 'mat': 1, 'clock': True, 'text': ['name', 'date']})
        c.subdirectory = "b"  # has no file
        self.assertEqual(self.state(), before)

    def test_no_leak_between_files(self):
        self.write("a", "time_delay: 30\none_of_n: 3")
        self.write("b", "fade_time: 1")
        c = self.make()
        before = self.state()
        c.subdirectory = "a"
        self.assertFalse(self.model.shuffle)
        c.subdirectory = "b"
        self.assertEqual(self.state(), dict(before, fade_time=1.0))

    def test_live_change_survives_unless_overridden(self):
        self.write("a", "fade_time: 1")
        c = self.make()
        c.subdirectory = "a"
        c.time_delay = 50
        c.subdirectory = "b"
        self.assertEqual((self.model.time_delay, self.model.fade_time), (50.0, 10.0))

    def test_shuffle_and_one_of_n_together(self):
        self.write("a", "one_of_n: 3\nshuffle: True")
        c = self.make()
        c.subdirectory = "a"
        self.assertEqual((self.model.shuffle, self.model.one_of_n), (False, 3))
        c.subdirectory = "b"
        self.assertEqual((self.model.shuffle, self.model.one_of_n), (True, 0))

    def test_reselect_rereads(self):
        self.write("a", "fade_time: 1")
        c = self.make()
        c.subdirectory = "a"
        self.write("a", "fade_time: 2")
        c.subdirectory = "a"
        self.assertEqual(self.model.fade_time, 2.0)
        c.subdirectory = "b"
        self.assertEqual(self.model.fade_time, 10.0)

    def test_root_and_mat_values(self):
        self.write("", "fade_time: 4\nmat_images: True")
        c = self.make()
        c.subdirectory = "a"  # inherits from its parent
        self.assertEqual((self.model.fade_time, self.viewer.get_matting_images()), (4.0, 0))
        c.subdirectory = "pics"
        self.assertEqual((self.model.fade_time, self.viewer.get_matting_images()), (4.0, 0))
        self.write("a", "mat_images: 0.3")
        c.subdirectory = "a"
        self.assertEqual(self.viewer.get_matting_images(), 0.3)

    def test_startup(self):
        self.write("", "time_delay: 1")
        c = self.make()
        self.viewer.slideshow_start = mock.Mock()
        with mock.patch("picframe.interface_peripherals.InterfacePeripherals"):
            c.start()
        self.assertEqual(self.model.time_delay, 5.0)  # minimum

    def test_bad_content_ignored(self):
        c = self.make()
        before = self.state()
        for text in ("", "[1, 2]", "a: [", "\x00", "subdirectory: b\npic_dir: /", "shuffle: maybe", "one_of_n: 2.5",
                     "fade_time: -1", "time_delay: .nan", "show_text: nmae", "mat_images: wide", "tags_filter: [a]"):
            self.write("a", text)
            c.subdirectory = "a"
            self.assertEqual(self.state(), before, text)
        self.write("a", "shuffle: maybe\nfade_time: 2")  # valid ones still used
        c.subdirectory = "a"
        self.assertEqual(self.model.fade_time, 2.0)

    def test_text_all_off_then_restore(self):
        self.write("a", "show_text: name")
        c = self.make()
        self.viewer.reset_name_tm = mock.Mock()
        self.model.get_current_pics = lambda: (mock.Mock(), None)
        enter = c._Controller__directory_config.enter
        c._Controller__directory_config.select(self.pics)
        c.set_show_text("title", "OFF")
        before = c.show_text
        self.assertNotIn("title", before)
        c.set_show_text()
        c.set_show_text()  # twice
        self.assertEqual(c.show_text, "")
        enter(os.path.join(self.pics, "a"))  # stays off in directories with their own setting
        self.assertEqual(c.show_text, "")
        self.viewer.reset_name_tm.reset_mock()
        c.restore_show_text()
        self.assertEqual(c.show_text, "name")
        self.viewer.reset_name_tm.assert_called_once()  # i.e. shown now
        enter(self.pics)
        self.assertEqual(c.show_text, before)

    def test_text_order(self):
        self.write("a", "show_text: folder name folder")
        self.write("b", "show_text: name folder")
        c = self.make()
        self.viewer.reset_name_tm = mock.Mock()
        enter = c._Controller__directory_config.enter
        c._Controller__directory_config.select(self.pics)
        c.show_text = "location date title"
        self.assertEqual(c.show_text, "location date title")
        pic = upstream_model.Pic("/x/p.jpg", 0, 1, title="T", location="L", exif_datetime=86400 * 365)
        with mock.patch("picframe.viewer_display.pi3d.FixedString") as fixed_string:
            self.viewer._ViewerDisplay__display = mock.Mock(width=100, height=100)
            self.viewer.get_brightness = lambda: 1.0
            fixed_string.return_value.sprite = mock.Mock(width=10, height=10)
            self.viewer._ViewerDisplay__make_text(pic, True)
            shown = fixed_string.call_args.args[1].split(" \u2022 ")
            self.assertEqual((shown[0], shown[2:]), ("L", ["T", "PAUSED"]))
            pic.location = None  # ones the picture doesn't have are left out
            self.viewer._ViewerDisplay__make_text(pic, False)
            self.assertEqual(len(fixed_string.call_args.args[1].split(" \u2022 ")), 2)
        c.set_show_text("date", "OFF")
        self.assertEqual(c.show_text, "location title")
        c.set_show_text("name", "ON")  # new ones go at the end
        c.set_show_text("date", "ON")  # returns to its place
        self.assertEqual(c.show_text, "location date title name")
        enter(os.path.join(self.pics, "a"))
        self.assertEqual(c.show_text, "folder name")
        enter(os.path.join(self.pics, "b"))
        self.assertEqual(c.show_text, "name folder")
        enter(self.pics)
        self.assertEqual(c.show_text, "location date title name")
        c.set_show_text()
        self.assertEqual(c.show_text, "")
        c.restore_show_text()
        self.assertEqual(c.show_text, "location date title name")
        for bad in ("name rubbish", True):
            with self.assertRaises(ValueError):
                c.show_text = bad
        self.assertEqual(c.show_text, "location date title name")
        self.assertEqual(viewer_display.parse_show_text("Folder, name date"), ["folder", "name", "date"])

    def test_folder_text(self):
        self.make()
        for folder, text in (("", "pics"), ("a", "a"), ("a/x/y", "a/x/y"), ("../pics2/z", "z")):
            fname = os.path.normpath(os.path.join(self.pics, folder, "p.jpg"))
            self.assertEqual(self.viewer.get_folder_text(fname), text)

    def test_text_one_on_after_all_off(self):
        c = self.make()
        self.viewer.reset_name_tm = mock.Mock()
        c.set_show_text()
        c.set_show_text("date", "OFF")
        self.assertEqual(c.show_text, "")
        c.set_show_text("title", True)
        self.assertEqual(c.show_text, "title")

    def test_text_restore_without_all_off(self):
        c = self.make()
        configured = self.state()['text']
        for key in configured:
            c.set_show_text(key, "OFF")
        c.restore_show_text()
        self.assertEqual(self.state()['text'], configured)

    def test_nested_display_settings(self):
        self.write("", "time_delay: 20\nfade_time: 1")
        os.makedirs(os.path.join(self.pics, "a", "x"))
        self.write("a", "time_delay: 30\nshow_text: name")
        self.write("a/x", "time_delay: 40")
        c = self.make()
        conf = c._Controller__directory_config
        conf.select(self.model.selected_directory)

        def enter(name):
            conf.enter(os.path.normpath(os.path.join(self.pics, name)))
            return (self.model.time_delay, self.model.fade_time, self.state()['text'] == ['name'])
        for _ in range(2):
            self.assertEqual(enter("a"), (30, 1, True))
            self.assertEqual(enter("a/x"), (40, 1, True))
            self.assertEqual(enter("b"), (20, 1, False))
            self.assertEqual(enter("a/x"), (40, 1, True))
            self.assertEqual(enter("a"), (30, 1, True))
            self.assertEqual(enter(""), (20, 1, False))
        conf.enter("/elsewhere")
        self.assertEqual(self.model.time_delay, 20)
        c.subdirectory = "a/x"  # inherits from all its parents
        self.assertEqual((self.model.time_delay, self.model.fade_time), (40, 1))

    def test_loop_uses_settings_of_picture(self):
        self.write("a", "time_delay: 30\nfade_time: 3")
        c = self.make()
        pics = [upstream_model.Pic(os.path.join(self.pics, d, "p.jpg"), 0, 1) for d in ("b", "a", "b")]
        seen = []

        def running(p, time_delay, fade_time, paused):
            seen.append((time_delay, fade_time, round(c._Controller__next_tm - model.time.time())))
            c._Controller__next_tm = 0
            return (len(seen) < 3, False, False)
        self.viewer.slideshow_is_running = running
        self.model.get_next_file = mock.Mock(side_effect=[(p, None) for p in pics])
        self.model.get_model_config()['image_attr'] = []
        c._Controller__interface_peripherals = mock.Mock()
        c.loop()
        self.assertEqual(seen, [(200, 10, 200), (30, 3, 30), (200, 10, 200)])


class TestPlaylist(unittest.TestCase):
    """Uses a real database"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pics = os.path.join(tmp.name, "my_pics")
        self.config_file = os.path.join(tmp.name, "c.yaml")
        self.db_file = os.path.join(tmp.name, "db")

    def make(self, files, **config):
        from PIL import Image
        for name in files:
            path = os.path.join(self.pics, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            Image.new("RGB", (4, 8) if "port" in name else (8, 4)).save(path)
        conf = {s: {} for s in ('viewer', 'mqtt', 'http', 'peripherals')}
        conf['model'] = dict(BASE, tags_filter='', shuffle=False, recent_n=0, load_geoloc=False, update_interval=0.01,
                             pic_dir=self.pics, db_file=self.db_file)
        conf['model'].update(config)
        with open(self.config_file, "w") as f:
            yaml.safe_dump(conf, f)
        m = model.Model(self.config_file)
        self.addCleanup(m.stop_image_chache)
        cache = m._Model__image_cache
        for _ in range(500):
            if len(image_cache.query_names(cache, "1")) == len(files):
                break
            model.time.sleep(0.02)
        return m

    def write(self, name, text):
        os.makedirs(os.path.join(self.pics, name), exist_ok=True)
        with open(os.path.join(self.pics, name, ".picframe_config"), "w") as f:
            f.write(text)

    def names(self, m):
        m.force_reload()
        m._Model__get_files()
        return [tuple(os.path.relpath(m._Model__image_cache.get_file_info(i)["fname"], self.pics) for i in entry)
                for entry in m._Model__file_list]

    FILES = ["a/1.jpg", "a/2.jpg", "b/1.jpg", "b/2.jpg", "b/3.jpg", "b/4.jpg", "b/x/1.jpg", "b/x/2.jpg", "c/1.jpg"]

    def test_one_of_n_only_in_subdirectory(self):
        self.write("b", "one_of_n: 2")
        self.write("b/x", "one_of_n: 0")
        m = self.make(self.FILES)
        got = [n for (n,) in self.names(m)]
        self.assertEqual(got[:2], ["a/1.jpg", "a/2.jpg"])
        self.assertIn(got[2], ("b/1.jpg", "b/2.jpg"))
        self.assertIn(got[3], ("b/3.jpg", "b/4.jpg"))
        self.assertEqual(got[4:], ["b/x/1.jpg", "b/x/2.jpg", "c/1.jpg"])

    def test_parent_settings_resume(self):
        self.write("b", "shuffle: True\none_of_n: 0")
        m = self.make(self.FILES, one_of_n=2)
        orders = set()
        for _ in range(30):
            got = [n for (n,) in self.names(m)]
            self.assertEqual(len(got), 8)  # one of a/1 a/2, all of b, then c/1
            self.assertTrue(got[0].startswith("a/"))
            self.assertEqual(sorted(got[1:7]), self.FILES[2:8])
            self.assertEqual(got[7], "c/1.jpg")
            orders.add(tuple(got[1:7]))
        self.assertGreater(len(orders), 1)

    def test_child_in_order_in_shuffled_parent(self):
        self.write("b", "shuffle: False")
        m = self.make(self.FILES, shuffle=True)
        for _ in range(30):
            got = [n for (n,) in self.names(m)]
            i = got.index("b/1.jpg")
            self.assertEqual(got[i:i + 6], self.FILES[2:8])
            self.assertEqual(sorted(got), self.FILES)

    def test_filter_in_subdirectory(self):
        self.write("b", "tags_filter: nothing")
        self.write("b/x", "tags_filter: ''")
        m = self.make(self.FILES)
        self.assertEqual([n for (n,) in self.names(m)],
                         ["a/1.jpg", "a/2.jpg", "b/x/1.jpg", "b/x/2.jpg", "c/1.jpg"])

    def test_no_files_unchanged_and_awkward_names(self):
        files = ["it's/1.jpg", "p_q/1.jpg", "pxq/1.jpg"]
        m = self.make(files)
        self.assertEqual([n for (n,) in self.names(m)], files)
        for name in ("it's", "p_q"):
            m.subdirectory = name
            self.assertEqual([n for (n,) in self.names(m)], [name + "/1.jpg"])

    def test_values_shown_and_changed_are_for_current_folder(self):
        self.write("b", "one_of_n: 2\ntags_filter: x")
        self.write("b/x", "tags_filter: ''")
        m = self.make(self.FILES, shuffle=True)
        c = Controller(m, ViewerDisplay(dict(m.get_viewer_config())))
        conf = c._Controller__directory_config
        conf.select(m.selected_directory)
        self.names(m)

        def shown(name):
            conf.enter(os.path.join(self.pics, name))
            return (c.current_folder, c.shuffle, c.one_of_n, c.tags_filter)
        self.assertEqual(shown("a"), ("a", True, 0, ""))
        self.assertEqual(shown("b"), ("b", False, 2, "x"))
        self.assertEqual(shown("b/x"), ("b/x", False, 2, ""))
        c.tags_filter = "z"  # owned by b/x
        c.one_of_n = "3"  # owned by b
        self.names(m)
        self.assertEqual(shown("b/x"), ("b/x", False, 3, "z"))
        self.assertEqual(shown("b"), ("b", False, 3, "x"))
        self.assertEqual(shown("a"), ("a", True, 0, ""))
        shown("b")
        c.shuffle = True  # suspends one_of_n
        c.tags_filter = ""
        self.names(m)
        self.assertEqual(shown("b"), ("b", True, 3, ""))
        got = [n for (n,) in self.names(m)]
        self.assertEqual(sorted(n for n in got if n.startswith("b/") and "x" not in n), self.FILES[2:6])
        with self.assertRaises(ValueError):
            c.one_of_n = "rubbish"
        shown("a")
        c.shuffle = False
        self.names(m)
        self.assertEqual(shown("a"), ("a", False, 0, ""))
        self.assertEqual(shown("b"), ("b", True, 3, ""))
        c.subdirectory = ""  # changes are forgotten
        self.names(m)
        self.assertEqual(shown("b"), ("b", False, 2, "x"))

    def test_portrait_pairs(self):
        self.write("b", "one_of_n: 0")
        m = self.make(["a/1port.jpg", "a/2.jpg", "a/3port.jpg", "b/1port.jpg", "b/2.jpg", "c/1.jpg"],
                      portrait_pairs=True)
        self.assertEqual(self.names(m), [("a/1port.jpg", "a/3port.jpg"), ("a/2.jpg",), ("b/1port.jpg",),
                                         ("b/2.jpg",), ("c/1.jpg",)])


if __name__ == "__main__":
    unittest.main()
