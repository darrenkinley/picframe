import argparse
import logging
import sys
from picframe_my import controller, model
from picframe_my import viewer_display


def main():
    logging.basicConfig(stream=sys.stdout, level=logging.INFO)
    logging.getLogger("start.py").info('starting %s', sys.argv)
    parser = argparse.ArgumentParser(prog="picframe_my", description="For -i and -v options use picframe")
    parser.add_argument("configfile", nargs='?', help="/path/to/configuration.yaml")
    args = parser.parse_args()
    m = model.Model(args.configfile) if args.configfile else model.Model()
    v = viewer_display.ViewerDisplay(m.get_viewer_config())
    c = controller.Controller(m, v)
    try:
        c.start()
        c.loop()
    finally:
        c.stop()  # even if there was an error, otherwise threads left running prevent exit


if __name__ == "__main__":
    main()
