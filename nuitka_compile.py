#!/usr/bin/env python3
# nuitka_compile.py
# Copyright Su Nie | BSD-3C License | https://github.com/can87683

# pip install zstandard --upgrade
# pip install "Nuitka[onefile]" --upgrade


"""
pip install "Nuitka[onefile]" setproctitle wheel zstandard
"""

import ast
import os
import pathlib
import shutil
import subprocess
import sys
import threading
import setproctitle

setproctitle.setproctitle(os.path.basename(sys.argv[0]))

os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
os.environ["DISABLE_TELEMETRY"] = "1"
os.environ["DO_NOT_TRACK"] = "1"
os.environ["TQDM_DISABLE"] = "1"


class NuitkaCompile:

    JOBS = 2
    LOW_MEMORY = True
    LTO = "no"
    ASSUME_DOWNLOADS = True
    RUN_AFTER_BUILD = True
    DATA_EXCLUDES = {"nuitka-crash-report.xml"}
    FULL_PACKAGES = {"rasterio"}

    PROBLEMATIC_PACKAGES = [
        "torch",
        "tensorflow",
        "keras",
        "sklearn",
        "cv2",
        "bokeh",
        "plotly",
        "seaborn",
        "statsmodels",
        "xgboost",
        "lightgbm",
        "catboost",
        "spacy",
        "nltk",
        "transformers",
        "flask",
        "django",
        "fastapi",
        "sqlalchemy",
        "psycopg2",
        "pymongo",
        "redis",
        "celery",
        "boto3",
        "botocore",
        "awscli",
        "azure",
        "google.cloud",
        "grpc",
        "protobuf",
        "cryptography",
        "paramiko",
        "fabric",
        "ansible",
        "pytest",
        "unittest",
        "nose",
        "hypothesis",
        "jupyter",
        "ipython",
        "notebook",
        "lab",
        "sphinx",
        "mkdocs",
    ]

    SAFE_PIL_EXCLUDES = [
        "PIL._avif",
        "PIL._webp",
        "PIL.ImageQt",
        "PIL._imagingmorph",
        "PIL._imagingmath",
        "PIL._imagingcms",
    ]

    DATA_EXTENSIONS = {
        ".csv",
        ".json",
        ".xml",
        ".yaml",
        ".yml",
        ".txt",
        ".ini",
        ".cfg",
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".ico",
        ".svg",
        ".ttf",
        ".otf",
    }

    STDLIB_MODULES = {
        "os",
        "sys",
        "math",
        "json",
        "csv",
        "time",
        "datetime",
        "threading",
        "queue",
        "configparser",
        "logging",
        "typing",
        "dataclasses",
        "socket",
        "subprocess",
        "shlex",
        "webbrowser",
        "ast",
        "shutil",
        "pathlib",
        "io",
        "re",
        "collections",
        "itertools",
        "functools",
        "abc",
        "contextlib",
        "copy",
        "enum",
        "hashlib",
        "hmac",
        "html",
        "http",
        "inspect",
        "keyword",
        "linecache",
        "locale",
        "operator",
        "pickle",
        "platform",
        "pprint",
        "random",
        "signal",
        "string",
        "struct",
        "tempfile",
        "textwrap",
        "traceback",
        "types",
        "urllib",
        "uuid",
        "warnings",
        "weakref",
        "xml",
        "zipfile",
        "zipimport",
        "PIL",
    }

    def __init__(self, script_path: pathlib.Path, output_name: str = ""):
        self.script_path = script_path.resolve()
        self.output_name = output_name
        self.root = pathlib.Path.cwd()
        self.is_win = sys.platform == "win32"

    def detect_data_files(self) -> list:
        files = []
        for ext in self.DATA_EXTENSIONS:
            files.extend(
                f.name
                for f in self.root.glob(f"*{ext}")
                if f.name not in self.DATA_EXCLUDES
            )
        return sorted(files)

    def scan_imports(self) -> set:
        with open(self.script_path, "r", encoding="utf-8") as f:
            tree = ast.parse(f.read())
        imports = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imports.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                imports.add(node.module.split(".")[0])
        return imports

    def detect_gui_plugin(self, imports: set) -> str:
        if "customtkinter" in imports or "tkinter" in imports:
            return "tk-inter"
        if "PyQt6" in imports:
            return "pyqt6"
        if "PyQt5" in imports:
            return "pyqt5"
        if "PySide6" in imports:
            return "pyside6"
        if "PySide2" in imports:
            return "pyside2"
        if "wx" in imports:
            return "wx"
        return ""

    def build(self):
        imports = self.scan_imports()
        print(f"==> Detected imports: {', '.join(sorted(imports))}")

        final_exclude = set(self.PROBLEMATIC_PACKAGES)
        data_files = self.detect_data_files()
        print(f"==> Data files: {', '.join(data_files)}")

        basename = self.script_path.stem
        if not self.output_name:
            self.output_name = f"{basename}.exe" if self.is_win else basename

        print(f"==> Building: {self.script_path.name} -> dist/{self.output_name}")

        for suffix in ("build", "dist", "onefile-build"):
            p = self.root / "dist" / f"{basename}.{suffix}"
            if p.exists():
                shutil.rmtree(p)

        cmd = [
            sys.executable,
            "-m",
            "nuitka",
            "--standalone",
            "--onefile",
            "--enable-plugin=anti-bloat",
            "--remove-output",
            f"--jobs={self.JOBS}",
            f"--lto={self.LTO}",
        ]

        if self.LOW_MEMORY:
            cmd.append("--low-memory")

        if self.ASSUME_DOWNLOADS:
            cmd.append("--assume-yes-for-downloads")

        if self.is_win:
            cmd.append("--windows-console-mode=disable")

        gui_plugin = self.detect_gui_plugin(imports)
        if gui_plugin:
            cmd.append(f"--enable-plugin={gui_plugin}")
            print(f"==> Auto-detected GUI plugin: {gui_plugin}")

        if gui_plugin == "tk-inter" and "PIL" in imports:
            cmd.append("--include-module=PIL._imaging")
            cmd.append("--include-module=PIL._imagingtk")
            cmd.append("--include-module=PIL._imagingft")

        for pkg in final_exclude:
            cmd.append(f"--nofollow-import-to={pkg}")

        for exc in self.SAFE_PIL_EXCLUDES:
            cmd.append(f"--nofollow-import-to={exc}")

        for imp in imports:
            if imp not in self.STDLIB_MODULES and imp not in final_exclude:
                cmd.append(f"--include-module={imp}")

        for pkg in self.FULL_PACKAGES & imports:
            cmd.append(f"--include-package={pkg}")
            cmd.append(f"--include-package-data={pkg}")

        for data_file in data_files:
            cmd.append(f"--include-data-files={data_file}={data_file}")

        cmd.extend(
            [
                "--output-dir=dist",
                f"--output-filename={self.output_name}",
                str(self.script_path),
            ]
        )

        print("==> Running Nuitka...")
        subprocess.check_call(cmd)
        print("==> Build successful.")

        binary_path = self.root / "dist" / self.output_name
        if not self.is_win:
            binary_path.chmod(0o755)

        if self.RUN_AFTER_BUILD:
            print(f"==> Running {binary_path}...")
            sys.exit(subprocess.call([str(binary_path)]))


if __name__ == "__main__":
    compiler = NuitkaCompile(pathlib.Path(sys.argv[1]), "".join(sys.argv[2:3]))
    compiler.build()