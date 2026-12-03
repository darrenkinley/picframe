"""Extra queries of the database of an ImageCache"""


def query_names(cache, where_clause, sort_clause='fname ASC'):
    """As query_cache() but always a flat list of (file_id, fname), without portrait pairs"""
    cursor = cache._ImageCache__db.cursor()
    cursor.row_factory = None
    sql = "SELECT file_id, fname FROM all_data WHERE {0} ORDER BY {1}".format(where_clause, sort_clause)
    try:
        return cursor.execute(sql).fetchall()
    except Exception:
        return []


def get_folders(cache):
    cursor = cache._ImageCache__db.cursor()
    cursor.row_factory = None
    return [row[0] for row in cursor.execute("SELECT name FROM folder WHERE missing = 0").fetchall()]
