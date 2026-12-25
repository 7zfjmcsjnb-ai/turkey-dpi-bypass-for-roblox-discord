"""py2app ile .app üretimi:  python3 setup.py py2app   (macOS, `pip install py2app rumps`)."""
from setuptools import setup

setup(
    app=["app.py"],
    options={"py2app": {"plist": {"LSUIElement": True, "CFBundleName": "Bypass",
                                   "CFBundleIdentifier": "com.bypass.menubar"}}},
    setup_requires=["py2app"],
)
