import os
import random
import time
from picframe import model
from picframe_my import image_cache
from picframe_my.directory_config import PLAYLIST_KEYS, directory_chain, is_inside, read_settings


# has the same class name as upstream's so that private names, e.g. self.__model, refer to the same attributes
class Model(model.Model):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.__blocks = {}  # directories below the selected one with their own settings affecting the list
        self.__block_changes = {}  # changes made to those since the directory was selected
        self.__one_of_n = 0
        val = self.get_model_config().get('one_of_n', 0)  # might not be in the config file
        try:
            self.one_of_n = val  # use setter, which might also turn off shuffle
        except (TypeError, ValueError, OverflowError):
            self.__logger.warning("Invalid value for config option 'one_of_n': %s. Ignoring it.", val)

    def get_next_file(self):
        if self.__file_index == self.__number_of_files and not self.shuffle and (self.__one_of_n > 1 or self.__blocks):
            self.__reload_files = True  # make new random choices at the end of the list
        return super().get_next_file()

    @property
    def selected_directory(self):
        return os.path.normpath(os.path.join(self.__pic_dir, self.__subdirectory))

    @property
    def top_directory(self):
        return os.path.normpath(self.__pic_dir)

    @property
    def one_of_n(self):
        return self.__one_of_n

    @one_of_n.setter
    def one_of_n(self, val):
        # raises an exception, leaving the current value unchanged, if val isn't a number. None is the same as 0
        self.__one_of_n = max(0, int(float(val or 0)))
        if self.__one_of_n > 1:
            self.shuffle = False  # one_of_n implies in-order display; shuffle can still be turned on later
        self.__reload_files = True

    def __get_files(self):
        directory = self.selected_directory
        blocks = {}
        for folder in self.__folders_below(directory):
            settings = {key: val for key, val in read_settings(folder).items() if key in PLAYLIST_KEYS}
            if settings:
                if settings.get("one_of_n", 0) > 1:
                    settings["shuffle"] = False
                settings.update(self.__block_changes.get(folder, {}))
                blocks[folder] = settings
        self.__blocks = blocks
        # local copies as they can be changed from another thread
        self.__file_list = self.__make_list(directory, blocks, dict(self.__where_clauses),
                                            self.shuffle, self.__one_of_n)
        self.__number_of_files = len(self.__file_list)
        self.__file_index = 0
        self.__num_run_through = 0
        self.__reload_files = False

    def __block_chain(self, directory):
        # settings of directory and its parents, below the selected directory, that have their own. Nearest first
        selected = self.selected_directory
        if directory == selected or not is_inside(directory, selected):
            return []
        blocks = self.__blocks
        return [(d, blocks[d]) for d in directory_chain(selected, directory)[:0:-1] if d in blocks]

    def get_list_setting(self, key, directory):
        """Value of one of PLAYLIST_KEYS in effect for the pictures in directory"""
        for _, settings in self.__block_chain(directory):
            if key in settings:
                return settings[key]
        return getattr(self, key)

    def set_list_setting(self, key, val, directory):
        """Change one of PLAYLIST_KEYS where the value for directory comes from, either the selected directory or
        one below it with its own setting. The latter lasts until a directory is selected"""
        keys = ("shuffle", "one_of_n") if key in ("shuffle", "one_of_n") else (key,)
        for owner, settings in self.__block_chain(directory):
            if any(k in settings for k in keys):
                if key == "one_of_n":
                    val = max(0, int(float(val or 0)))
                change = {key: val}
                if key == "one_of_n" and val > 1:
                    change["shuffle"] = False
                self.__block_changes.setdefault(owner, {}).update(change)
                settings.update(change)
                self.__reload_files = True
                return
        setattr(self, key, val)

    def clear_block_changes(self):
        self.__block_changes = {}

    def __folders_below(self, directory):
        folders = set()
        for folder in image_cache.get_folders(self.__image_cache):
            if is_inside(folder, directory):
                folders.update(directory_chain(directory, folder))
        folders.discard(directory)
        return sorted(folders)

    @staticmethod
    def __inside_clause(directory):
        # not LIKE because _ and % in directory names would be wildcards
        prefix = directory.rstrip("/") + "/"
        return "substr(fname, 1, {}) = '{}'".format(len(prefix), prefix.replace("'", "''"))

    def __make_list(self, directory, blocks, where_clauses, shuffle, one_of_n):
        """Returns the list for directory. The files in each directory in blocks are kept together, using
        its own settings, at the place in the order that its first file would have had"""
        blocks = {d: settings for d, settings in blocks.items() if d != directory and is_inside(d, directory)}
        children = [d for d in blocks if not any(d != other and is_inside(d, other) for other in blocks)]
        sort_clause = self.__get_sort_clause(shuffle)

        where_list = [self.__inside_clause(directory)]
        where_list.extend("NOT " + self.__inside_clause(child) for child in children)
        where_list.extend(where_clauses.values())
        own_list = self.__image_cache.query_cache(" AND ".join(where_list), sort_clause)
        if one_of_n > 1 and not shuffle:  # keep one randomly chosen entry from each group of N
            own_list = [random.choice(own_list[i:i + one_of_n]) for i in range(0, len(own_list), one_of_n)]

        child_lists = []
        for child in children:
            settings = blocks[child]
            child_where = dict(where_clauses)
            for key, field in (("location_filter", "location"), ("tags_filter", "tags")):
                if key in settings:
                    child_where.pop(key, None)
                    clause = self.__build_filter(settings[key], field) if settings[key] else None
                    if clause:
                        child_where[key] = clause
            child_shuffle = settings.get("shuffle", shuffle)
            child_n = settings.get("one_of_n", one_of_n)
            child_list = self.__make_list(child, blocks, child_where, child_shuffle, child_n)
            if child_list:
                child_lists.append((child, child_list))
        if not child_lists:
            return own_list

        if shuffle:
            parts = [[entry] for entry in own_list]
            for _, child_list in child_lists:
                parts.insert(random.randint(0, len(parts)), child_list)
        else:
            # filters left out as a child might replace them so its first file might not match these
            rank = {}
            first = {}
            for i, (file_id, fname) in enumerate(image_cache.query_names(self.__image_cache, self.__inside_clause(directory), sort_clause)):
                rank[file_id] = i
                for child, _ in child_lists:
                    if child not in first and is_inside(fname, child):
                        first[child] = i
            last = len(rank)  # in case files were added between queries
            ranked = [(rank.get(entry[0], last), [entry]) for entry in own_list]
            ranked.extend((first.get(child, last), child_list) for child, child_list in child_lists)
            ranked.sort(key=lambda item: item[0])
            parts = [part for _, part in ranked]
        return [entry for part in parts for entry in part]

    def __get_sort_clause(self, shuffle):
        sort_list = []
        recent_n = self.get_model_config()["recent_n"]
        if recent_n > 0:
            sort_list.append("last_modified < {:.0f}".format(time.time() - 3600 * 24 * recent_n))

        if shuffle:
            sort_list.append("RANDOM()")
        else:
            if self.__col_names is None:
                self.__col_names = self.__image_cache.get_column_names()  # do this once
            for col in self.__sort_cols.split(","):
                colsplit = col.split()
                if colsplit and colsplit[0] in self.__col_names and (
                        len(colsplit) == 1 or colsplit[1].upper() in ("ASC", "DESC")):
                    sort_list.append(col)
            sort_list.append("fname ASC")  # always finally sort on this in case nothing else to sort on or sort_cols is "" # noqa: E501
        return ",".join(sort_list)
