"""Digger. Zanim cokolwiek zaimportuje numpy/librosa: analiza BPM w tle ma używać najwyżej 2 wątków,
żeby nie zagłodzić odtwarzania w przeglądarce (użytkownik słucha, gdy porcja jeszcze się dopełnia).
Zmienne można nadpisać w środowisku."""
import os

for _var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMBA_NUM_THREADS"):
    os.environ.setdefault(_var, "2")
