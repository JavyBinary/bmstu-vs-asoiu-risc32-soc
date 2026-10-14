#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os
import sys

# Добавление sw в системный путь и запуск единого диспетчера
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "sw"))
import run

if __name__ == "__main__":
    run.main()
