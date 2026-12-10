"""Visible test suite package.

An explicit package keeps ``python -m unittest tests.<module>`` working and
lets future tier directories (``tests/<layer>/``) be imported consistently.
Discovery still runs with ``unittest discover -s tests``; the discovery
manifest test guards that no test silently disappears when files move.
"""
