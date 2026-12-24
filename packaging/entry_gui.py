"""Точка входа оконного исполняемого файла."""

import multiprocessing
import sys

from ai_coach.cli import gui_main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(gui_main())
