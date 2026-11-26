from __future__ import annotations

import sys


def main() -> None:
    if "--browser" in sys.argv:
        from ui.browser import run_browser

        run_browser()
        return

    from ui.app import DownloaderApp

    app = DownloaderApp()
    app.mainloop()


if __name__ == "__main__":
    main()
