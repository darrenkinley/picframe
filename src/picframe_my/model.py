import os
import random
import time
from picframe import model


# has the same class name as upstream's so that private names, e.g. self.__model, refer to the same attributes
class Model(model.Model):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.__one_of_n = 0
        val = self.get_model_config().get('one_of_n', 0)  # might not be in the config file
        try:
            self.one_of_n = val  # use setter, which might also turn off shuffle
        except (TypeError, ValueError, OverflowError):
            self.__logger.warning("Invalid value for config option 'one_of_n': %s. Ignoring it.", val)

    def get_next_file(self):
        if self.__file_index == self.__number_of_files and not self.shuffle and self.__one_of_n > 1:
            self.__reload_files = True  # make new random choices at the end of the list
        return super().get_next_file()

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
        if self.subdirectory != "":
            picture_dir = os.path.join(self.__pic_dir, self.subdirectory)  # TODO catch, if subdirecotry does not exist
        else:
            picture_dir = self.__pic_dir
        where_list = ["fname LIKE '{}/%'".format(picture_dir)]  # TODO / on end to stop 'test' also selecting test1 test2 etc  # noqa: E501
        where_list.extend(self.__where_clauses.values())

        if len(where_list) > 0:
            where_clause = " AND ".join(where_list)  # TODO now always true - remove unreachable code
        else:
            where_clause = "1"

        sort_list = []
        recent_n = self.get_model_config()["recent_n"]
        if recent_n > 0:
            sort_list.append("last_modified < {:.0f}".format(time.time() - 3600 * 24 * recent_n))

        if self.shuffle:
            sort_list.append("RANDOM()")
        else:
            if self.__col_names is None:
                self.__col_names = self.__image_cache.get_column_names()  # do this once
            for col in self.__sort_cols.split(","):
                colsplit = col.split()
                if colsplit[0] in self.__col_names and (len(colsplit) == 1 or colsplit[1].upper() in ("ASC", "DESC")):
                    sort_list.append(col)
            sort_list.append("fname ASC")  # always finally sort on this in case nothing else to sort on or sort_cols is "" # noqa: E501
        sort_clause = ",".join(sort_list)

        self.__file_list = self.__image_cache.query_cache(where_clause, sort_clause)
        n = self.__one_of_n  # local copy as it can be changed from another thread
        if n > 1 and not self.shuffle:  # keep one randomly chosen entry from each group of N
            self.__file_list = [random.choice(self.__file_list[i:i + n])
                                for i in range(0, len(self.__file_list), n)]
        self.__number_of_files = len(self.__file_list)
        self.__file_index = 0
        self.__num_run_through = 0
        self.__reload_files = False
