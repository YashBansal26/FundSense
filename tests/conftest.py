import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

# never start a background data refresh from tests
os.environ.setdefault("AUTO_REFRESH", "0")
