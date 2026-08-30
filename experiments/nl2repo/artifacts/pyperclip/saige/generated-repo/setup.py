"""Installable package configuration for pyperclip."""

from __future__ import annotations

import os
import subprocess
import sys

from setuptools import Command, find_packages, setup


ROOT = os.path.dirname(os.path.abspath(__file__))


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as fp:
        return fp.read()


class VerifyCommand(Command):
    """Run the test suite as a lightweight install-time smoke check."""

    description = "run pyperclip self-checks"
    user_options = []

    def initialize_options(self):
        pass

    def finalize_options(self):
        pass

    def run(self):
        try:
            subprocess.check_call([sys.executable, "-m", "pytest", "tests"])
        except subprocess.CalledProcessError:
            subprocess.check_call([sys.executable, "-m", "unittest", "discover", "tests"])


setup(
    name="pyperclip",
    version="1.10.0",
    description="A cross-platform clipboard module for Python.",
    long_description=read("README.md"),
    long_description_content_type="text/markdown",
    author="Al Sweigart",
    author_email="al@inventwithpython.com",
    url="https://github.com/asweigart/pyperclip",
    license="BSD-3-Clause",
    package_dir={"": "src"},
    packages=find_packages("src"),
    include_package_data=True,
    python_requires=">=3.7",
    install_requires=[],
    tests_require=["pytest==8.2.2", "mypy==1.10.0"],
    extras_require={
        "dev": [
            "pytest==8.2.2",
            "mypy==1.10.0",
        ]
    },
    cmdclass={"verify": VerifyCommand},
    classifiers=[
        "Development Status :: 5 - Production/Stable",
        "Intended Audience :: Developers",
        "License :: OSI Approved :: BSD License",
        "Operating System :: OS Independent",
        "Programming Language :: Python :: 3",
        "Topic :: Software Development :: Libraries :: Python Modules",
    ],
)
