"""Gütetabelle als Schritt des Ablaufs (siehe stadtsim/guete.py).  Aufruf: python -m stadtsim.schritte.guete_schritt <stadt>"""
import sys
from stadtsim.guete import guete
guete(sys.argv[1])
