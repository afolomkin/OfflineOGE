# -*- coding: utf-8 -*-
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shootlib as L

L.make_root()

from app.stats.hub import StatisticsHubWindow

hub = StatisticsHubWindow(L.root)
L.pump(2.0)
hub._show_class_stats()
L.grab_tk(hub.window, "stats_01_class")
