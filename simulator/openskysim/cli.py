"""Command line: openskysim gui | run | record | site | scenarios"""
from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path

from . import scenario
from .replay import export_site, record, write_replay
from .server import serve
from .sim import Simulation


def load_controller(spec):
    """Load `path/to/file.py:ClassName` and create one instance."""
    if not spec:
        return None
    path, _, name = spec.rpartition(":")
    if not path:
        raise SystemExit("--controller must look like my_controller.py:MyController")
    module = importlib.util.spec_from_file_location("openskysim_user_controller", path)
    code = importlib.util.module_from_spec(module)
    module.loader.exec_module(code)
    return getattr(code, name)()


def main(argv=None):
    ap = argparse.ArgumentParser(prog="openskysim", description="Urban air mobility traffic simulator")
    sub = ap.add_subparsers(dest="command", required=True)
    for name, text in (("gui", "open the live 3D view"), ("run", "run without graphics and print the results"),
                       ("record", "save a replay file")):
        p = sub.add_parser(name, help=text)
        p.add_argument("scenario", nargs="?", default="helsinki_calm", help="built-in name or a .json file")
        p.add_argument("--seed", type=int)
        p.add_argument("--controller", help="my_controller.py:MyController")
        if name == "gui":
            p.add_argument("--port", type=int, default=8000)
        if name == "record":
            p.add_argument("--out", default="replay.json")
    p = sub.add_parser("site", help="write a static website of recorded runs")
    p.add_argument("out")
    sub.add_parser("scenarios", help="list the built-in scenarios")
    args = ap.parse_args(argv)

    if args.command == "scenarios":
        for name in scenario.names():
            print(f"{name:18} {scenario.load_scenario(name)['summary']}")
    elif args.command == "site":
        print(export_site(args.out))
    elif args.command == "gui":
        serve(args.scenario, args.port, args.seed, load_controller(args.controller))
    elif args.command == "run":
        sim = Simulation(args.scenario, load_controller(args.controller), args.seed).run()
        print(json.dumps(sim.metrics(), indent=2))
    else:
        write_replay(record(args.scenario, args.seed, controller=load_controller(args.controller)), args.out)
        print(Path(args.out).resolve())


if __name__ == "__main__":
    main()
