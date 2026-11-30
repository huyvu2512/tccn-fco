import ctypes
import sys

from app.win_input import enable_dpi_awareness, is_admin


def _ensure_admin() -> None:
    if is_admin() or "--no-elevate" in sys.argv:
        return
    params = " ".join(f'"{a}"' for a in sys.argv)
    rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, params, None, 1)
    if rc > 32:
        sys.exit(0)


_ensure_admin()
enable_dpi_awareness()

from app.gui import MainApp


def main() -> None:
    app = MainApp()
    app.mainloop()


if __name__ == "__main__":
    main()
