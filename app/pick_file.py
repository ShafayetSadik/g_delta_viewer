"""Run the desktop dialog on its own main thread, outside the web server."""
import json
import shutil
import subprocess
import sys


def choose(extension):
    patterns = ("*.tif", "*.tiff", "*.TIF", "*.TIFF") if extension == "tif" else (
        "*." + extension, "*." + extension.upper())
    title = "Choose " + extension.upper()
    if sys.platform.startswith("linux") and shutil.which("zenity"):
        result = subprocess.run(["zenity", "--file-selection", "--title=" + title,
                                 "--file-filter=" + " ".join(patterns)], capture_output=True, text=True)
        if result.returncode == 1 and not result.stderr:
            return ""
        result.check_returncode()
        return result.stdout.rstrip("\n")

    from tkinter import Tk, filedialog
    root = Tk()
    root.withdraw()
    try:
        return filedialog.askopenfilename(parent=root, title=title,
                                          filetypes=[(extension.upper(), patterns), ("All files", "*")])
    finally:
        root.destroy()


if __name__ == "__main__":
    print(json.dumps(choose(sys.argv[1])))
