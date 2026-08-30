"""Packaging configuration for pyperclip."""

from setuptools import find_packages, setup


with open("README.md", "r", encoding="utf-8") as fh:
    long_description = fh.read()


setup(
    name="pyperclip",
    version="1.9.0",
    description="A cross-platform clipboard module for Python.",
    long_description=long_description,
    long_description_content_type="text/markdown",
    author="Al Sweigart",
    author_email="al@inventwithpython.com",
    url="https://github.com/asweigart/pyperclip",
    license="BSD-3-Clause",
    package_dir={"": "src"},
    packages=find_packages("src"),
    python_requires=">=3.7",
    install_requires=[],
    extras_require={
        "test": [
            "pytest==8.2.2",
            "mypy==1.10.0",
        ],
        "pyobjc": ["pyobjc>=9.0"],
        "qt": ["PyQt5>=5.15.0", "qtpy>=1.11.0"],
    },
    classifiers=[
        "Development Status :: 5 - Production/Stable",
        "Intended Audience :: Developers",
        "License :: OSI Approved :: BSD License",
        "Operating System :: Microsoft :: Windows",
        "Operating System :: MacOS :: MacOS X",
        "Operating System :: POSIX :: Linux",
        "Programming Language :: Python :: 3",
        "Topic :: Desktop Environment",
        "Topic :: System",
    ],
)
