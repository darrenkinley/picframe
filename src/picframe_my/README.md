# picframe_my

Changes to picframe, kept in this package so that no upstream file is edited and merging doesn't cause conflicts.

Run with `python -m picframe_my [configuration.yaml]`. The `picframe` command still runs the original.

Install with `pip install -e .`, as other kinds of install leave out the html files.

## Settings

In `configuration.yaml`, all optional:

* `model: one_of_n: 0` - if N > 1 shuffle is set to False, the pictures are taken in order in groups of N and one
  randomly chosen picture from each group is shown. New choices are made each time through the list. Can be changed
  by MQTT and http.
* `http: path:` - set this to the full path of `src/picframe_my/html`, to use its control page.
* `viewer: show_text:` - the fields are shown in the order given.

## Directory settings

If a directory in `pic_dir` contains a file called `.picframe_config` the settings in it are used for the pictures in
it, and below it, instead of its parent's. It can have any of these, without section headings: show_text, mat_images,
show_clock, time_delay, fade_time, location_filter, tags_filter, shuffle, one_of_n

## After merging upstream

Run `python -m pytest test`. If `test_my_upstream_unchanged.py` fails, upstream changed code that is replaced, extended
or copied here. Check it, copy any changes that matter, then accept it with
`python test/test_my_upstream_unchanged.py`.
