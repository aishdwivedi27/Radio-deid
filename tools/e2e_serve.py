"""Start a throwaway station for the Playwright end-to-end tests (Phase 6).

Wipes ``web/e2e/.run``, writes the synthetic sample inbox there (``tests/fixtures/make_sample_data.py``:
SYNTHETIC-DEMO / DEMO- markers only), then serves the app on 127.0.0.1 with its data root inside the same
folder. Playwright starts this as its web server and seeds the users itself (``web/e2e/global-setup.ts``).

    python tools/e2e_serve.py [port]
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
RUN = REPO / "web" / "e2e" / ".run"


def main() -> int:
    port = sys.argv[1] if len(sys.argv) > 1 else "8799"
    if RUN.exists():
        shutil.rmtree(RUN)
    RUN.mkdir(parents=True)
    inbox = RUN / "inbox"
    subprocess.run(
        [sys.executable, str(REPO / "tests" / "fixtures" / "make_sample_data.py"), str(inbox)], check=True
    )
    env = dict(
        os.environ,
        DEID_DATA_ROOT=str(RUN / "data"),
        DEID_PORT=port,
        DEID_VIEWER_PORT=str(int(port) + 1),  # never the station's viewer port (D-071)
        DEID_SETTINGS=str(RUN / "none.toml"),
    )
    return subprocess.call([sys.executable, "-m", "app", "serve"], cwd=REPO, env=env)


if __name__ == "__main__":
    raise SystemExit(main())
