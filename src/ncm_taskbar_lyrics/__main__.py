from __future__ import annotations

import sys


def main() -> None:
    if "--watch" in sys.argv[1:]:
        from .watcher import main as watch_main

        watch_main()
        return
    from .watcher import mark_visible_app_starting

    # Mark before importing Qt so the helper does not start a second copy
    # while this process is still coming up, which would open settings.
    mark_visible_app_starting()
    from .app import main as app_main

    app_main()


if __name__ == "__main__":
    main()
