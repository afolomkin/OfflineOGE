"""Central re-export of third-party libraries used across the app package.

Every class module does ``from app._deps import *`` to get the exact same
name bindings that start.py had at module scope (``ctk``, ``tk``, ``pd``,
``np``, ``Frame``, ``Toplevel``, ``messagebox`` …). This keeps the class
bodies unchanged and avoids rewriting hundreds of library references.

Imports are kept in the same order as start.py so Matplotlib's backend
selection happens before ``pyplot`` is imported.
"""
from __future__ import annotations


import tkinter as tk
from tkinter import Tk, Label, Canvas, LabelFrame
import textwrap
import sys
import ctypes
import os
import random
import glob
import json
import time
import threading
import socket
import webbrowser
import shutil
import subprocess
import csv
import getpass

from datetime import datetime, timedelta
from collections import Counter, defaultdict
from tkinter import (
    Toplevel,
    Frame,
    Button,
    Entry,
    StringVar,
    BooleanVar,
    IntVar,
    PhotoImage,
    NW,
    CENTER,
    END,
    LEFT,
    RIGHT,
    TOP,
    BOTTOM,
    BOTH,
    X,
    Y,
    VERTICAL,
    HORIZONTAL,
    EW,
    NS,
    N,
    S,
    E,
    W,
    INSERT,
    FLAT,
    SOLID,
    messagebox,
    simpledialog,
    scrolledtext,
    ttk,
    filedialog,
    Scrollbar,
)


from PIL import Image, ImageTk, ImageGrab
from tkcalendar import DateEntry
from pandastable import Table

from cryptography.fernet import Fernet

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas as pdf_canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
import matplotlib

matplotlib.use("TkAgg")
import matplotlib.pyplot as plt

import numpy as np
from scipy.ndimage import gaussian_filter

import pandas as pd
import seaborn as sns

import customtkinter as ctk

import plotly.graph_objects as go
from plotly.offline import plot
from plotly.subplots import make_subplots

import sqlite3
import chardet
import locale
