import importlib.util
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load():
    spec = importlib.util.spec_from_file_location("vpn", os.path.join(ROOT, "bin", "vpn.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
