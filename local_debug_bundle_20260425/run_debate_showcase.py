from __future__ import annotations

import os

from integrated_debate_app.server import main


if __name__ == "__main__":
    os.environ.pop("USE_MOCK", None)
    main()
