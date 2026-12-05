"""Fails if an upstream change might affect picframe_my, even though git merged it without a conflict.

It compares the upstream code that picframe_my replaces, extends or copies with what it was. After checking the
changes, and copying any that matter to picframe_my, accept them with: python test/test_my_upstream_unchanged.py
"""
import ast
import hashlib
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(os.path.dirname(HERE), "src")
HASHES = os.path.join(HERE, "my_upstream_hashes.json")
CLASSES = {"model": "Model", "controller": "Controller", "viewer_display": "ViewerDisplay",
           "interface_mqtt": "InterfaceMQTT"}
# not overridden, but picframe_my depends on how they work
ALSO = {"image_cache.ImageCache": ["__init__", "query_cache", "__update_schema"],
        "interface_http.InterfaceHttp": ["__init__"],
        "interface_mqtt.InterfaceMQTT": ["publish_state", "__setup_number"],
        "viewer_display.ViewerDisplay": ["is_video_playing", "stop_video"],
        "video_streamer.VideoStreamer": ["__init__"],
        "video_player.VideoPlayer": ["setup"],
        "video_player": ["main"],
        "start": ["main"]}
# private attributes that picframe_my adds
ADDED = {"model": {"__has_blocks", "__blocks", "__block_changes", "__one_of_n"},
         "controller": {"__directory_config", "__looping", "__stopped"},
         "viewer_display": {"__text_order"}}
COPIED = ["picframe/html/index.html", "picframe/html/pf_functions.js"]


def parse(path):
    with open(path, encoding="utf-8") as f:
        source = f.read()
    return source, ast.parse(source)


def get_body(tree, class_name):
    return next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == class_name).body


def functions(source, body):
    """dict of source, including decorators, by name. Getters and setters are joined"""
    found = {}
    for node in body:
        if isinstance(node, ast.FunctionDef):
            first = min([node.lineno] + [d.lineno for d in node.decorator_list])
            text = "\n".join(line.rstrip() for line in source.splitlines()[first - 1:node.end_lineno])
            found[node.name] = found.get(node.name, "") + text
    return found


def upstream_functions(name):
    module, _, class_name = name.partition(".")
    source, tree = parse(os.path.join(SRC, "picframe", module + ".py"))
    return functions(source, get_body(tree, class_name) if class_name else tree.body)


def my_path(module):
    return os.path.join(SRC, "picframe_my", module + ".py")


def my_classes():
    for module, class_name in CLASSES.items():
        if os.path.exists(my_path(module)):
            source, tree = parse(my_path(module))
            yield module + "." + class_name, source, get_body(tree, class_name)


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def current_hashes():
    wanted = {name: set(names) for name, names in ALSO.items()}
    for name, source, body in my_classes():
        overridden = set(functions(source, body)) & set(upstream_functions(name))
        wanted.setdefault(name, set()).update(overridden)
    hashes = {}
    for name, names in wanted.items():
        upstream = upstream_functions(name)
        for function in names:
            hashes[name + "." + function] = digest(upstream.get(function, "missing"))
    for path in COPIED:
        with open(os.path.join(SRC, path), encoding="utf-8") as f:
            hashes[path] = digest(f.read())
    return hashes


def privates(nodes, context=None):
    return {n.attr for node in nodes for n in ast.walk(node)
            if isinstance(n, ast.Attribute) and n.attr.startswith("__") and not n.attr.endswith("__")
            and (context is None or isinstance(n.ctx, context))}


def test_upstream_unchanged():
    with open(HASHES, encoding="utf-8") as f:
        expected = json.load(f)
    current = current_hashes()
    changed = sorted(k for k in expected.keys() | current.keys() if expected.get(k) != current.get(k))
    assert not changed, "upstream code used by picframe_my has changed, see " + __file__


def test_private_names():
    """Private names used must exist, and ones added must not also be used by upstream for something else"""
    for name, source, body in my_classes():
        module, class_name = name.split(".")
        _, tree = parse(os.path.join(SRC, "picframe", module + ".py"))
        upstream_body = get_body(tree, class_name)
        upstream = privates(upstream_body, ast.Store) | set(upstream_functions(name))
        mine = set(functions(source, body))
        added = ADDED.get(module, set())
        assert privates(body) <= upstream | mine | added, name
        assert not added & upstream, name


if __name__ == "__main__":
    with open(HASHES, "w", encoding="utf-8") as f:
        json.dump(current_hashes(), f, indent=1, sort_keys=True)
        f.write("\n")
