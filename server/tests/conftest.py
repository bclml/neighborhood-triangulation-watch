import sys
from pathlib import Path

# Make `import app` work when running pytest from the /server folder.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def pytest_configure(config):
    config.addinivalue_line("markers", "slow: real-time simulator runs (~15 s)")
