"""Punkt wejścia Digger.exe."""
import multiprocessing
import sys

from digger.desktop import main

multiprocessing.freeze_support()
sys.exit(main())
