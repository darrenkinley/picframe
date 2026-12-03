"""Per directory settings, read from a file in the selected picture directory."""

import logging
import math
import os
import threading
import yaml

CONFIG_NAME = ".picframe_config"
TEXT_KEYS = ("title", "caption", "name", "date", "location", "folder")
MIN_TIME_DELAY = 5.0  # same limit as Controller.time_delay


def _bool(val):
    if not isinstance(val, bool):
        raise ValueError("must be True or False")
    return val


def _number(val):
    if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val) or val < 0:
        raise ValueError("must be a number, zero or more")
    return float(val)


def _integer(val):
    if val is None:
        return 0
    number = _number(val)
    if number != int(number):
        raise ValueError("must be a whole number")
    return int(number)


def _filter(val):
    if val is None:
        return ""
    if isinstance(val, (list, dict, bool)):
        raise ValueError("must be text")
    return str(val)


def _mat_images(val):
    if isinstance(val, bool):
        return str(val)  # set_matting_images() would treat a bool as a number
    return _number(val)


def parse_show_text(val):
    """Returns list of the fields in val, in order"""
    if val is None:
        return []
    if not isinstance(val, str):
        raise ValueError("must be text")
    words = val.lower().split()
    unknown = [word for word in words if word not in TEXT_KEYS]
    if unknown:
        raise ValueError("unknown: {}".format(" ".join(unknown)))
    return list(dict.fromkeys(words))  # no repeats


# also the order in which settings are applied: one_of_n is after shuffle because it turns it off
PARSERS = {
    "show_text": parse_show_text,
    "mat_images": _mat_images,
    "show_clock": _bool,
    "time_delay": lambda val: max(MIN_TIME_DELAY, _number(val)),
    "fade_time": _number,
    "location_filter": _filter,
    "tags_filter": _filter,
    "shuffle": _bool,
    "one_of_n": _integer,
}
# these determine which pictures are in the list, the others how each one is displayed
PLAYLIST_KEYS = ("location_filter", "tags_filter", "shuffle", "one_of_n")
DISPLAY_KEYS = tuple(key for key in PARSERS if key not in PLAYLIST_KEYS)

logger = logging.getLogger("directory_config")


def is_inside(path, directory):
    """True if path is directory, or anywhere below it."""
    return path == directory or path.startswith(directory.rstrip("/") + "/")


def directory_chain(root, directory):
    """List of directories from root down to directory, including both."""
    if not is_inside(directory, root):
        return [directory]
    chain = [directory]
    while chain[0] != root:
        chain.insert(0, os.path.dirname(chain[0]))
    return chain


def read_settings(directory):
    """Return a dict of the valid settings in the directory's file, empty if there isn't one."""
    path = os.path.join(directory, CONFIG_NAME)
    try:
        with open(path, "r", encoding="utf-8") as stream:
            content = yaml.safe_load(stream)
    except (FileNotFoundError, NotADirectoryError):
        return {}
    except (OSError, ValueError, yaml.YAMLError) as e:
        logger.warning("Can't read %s: %s", path, e)
        return {}
    if content is None:  # empty file
        return {}
    if not isinstance(content, dict):
        logger.warning("Ignoring %s: it must contain 'name: value' lines", path)
        return {}
    settings = {}
    for key, val in content.items():
        if key not in PARSERS:
            logger.warning("Ignoring '%s' in %s: it can't be set per directory", key, path)
            continue
        try:
            settings[key] = PARSERS[key](val)
        except (ValueError, OverflowError) as e:
            logger.warning("Ignoring invalid value for '%s' in %s: %s", key, path, e)
    return settings


class DirectoryConfig:
    """Applies the settings in CONFIG_NAME files to the model and viewer.

    The file is YAML, using the names in configuration.yaml but without the
    section headings, and can contain any of the keys in PARSERS. A directory's
    settings override those of its parent, and are undone on leaving it.

    Display settings follow the directory of the picture being shown. Playlist
    settings set here are those of the selected directory, Model uses the ones
    in directories below that when it makes the list of files.
    """

    def __init__(self, model, viewer):
        self.__model = model
        self.__viewer = viewer
        self.current = model.top_directory  # directory of the picture being shown
        self.__lock = threading.RLock()  # select is called from http and mqtt threads
        # both are lists, from the top directory down, of (directory, values in use before entering it)
        self.__playlist_stack = []
        self.__display_stack = []

    def select(self, directory):
        """Use the settings for a newly selected directory. Files are always read again."""
        with self.__lock:
            chain = directory_chain(self.__model.top_directory, directory)
            self.__change(self.__display_stack, chain, DISPLAY_KEYS, 0)
            self.__change(self.__playlist_stack, chain, PLAYLIST_KEYS, 0)
            self.current = directory

    def enter(self, directory):
        """Use the display settings for the directory containing the picture about to be shown."""
        with self.__lock:
            if not is_inside(directory, self.__model.top_directory):
                return  # e.g. the no files image
            chain = directory_chain(self.__model.top_directory, directory)
            keep = 0
            for (current, _), new in zip(self.__display_stack, chain):
                if current != new:
                    break
                keep += 1
            self.__change(self.__display_stack, chain, DISPLAY_KEYS, keep)
            self.current = directory

    def __change(self, stack, chain, keys, keep):
        # leave all but the first keep directories then enter the rest of chain
        while len(stack) > keep:
            _, saved = stack.pop()
            for key in reversed(keys):  # shuffle after one_of_n so its saved value is kept
                if key in saved:
                    self.__set(key, saved[key])
        for directory in chain[keep:]:
            settings = {key: val for key, val in read_settings(directory).items() if key in keys}
            to_save = set(settings)
            if "one_of_n" in settings:
                to_save.add("shuffle")  # can be changed by setting one_of_n
            stack.append((directory, {key: self.__get(key) for key in to_save}))
            for key in keys:
                if key in settings:
                    self.__set(key, settings[key])
            if settings:
                logger.info("Applied %s from %s", settings, directory)

    def __get(self, key):
        if key == "show_text":
            return self.__viewer.text_state
        if key == "mat_images":
            return self.__viewer.get_matting_images()
        if key == "show_clock":
            return self.__viewer.clock_is_on
        return getattr(self.__model, key)

    def __set(self, key, val):
        if key == "show_text":
            if isinstance(val, tuple):  # saved state, rather than from a file
                self.__viewer.text_state = val
            else:
                self.__viewer.set_text_fields(val)
        elif key == "mat_images":
            self.__viewer.set_matting_images(val)
        elif key == "show_clock":
            self.__viewer.clock_is_on = val
        else:
            setattr(self.__model, key, val)
