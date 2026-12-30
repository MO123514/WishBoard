"""Build an offline Windows executable from the checked-out desktop and core."""
import os
import subprocess
import sys
from pathlib import Path


def badge(path):
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (512, 512))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle((8, 8, 504, 504), 128, fill="#2563eb")
    draw.line([(104,160),(176,360),(256,184),(336,360),(408,160)], fill="white", width=40, joint="curve")
    for x in (104,408):
        draw.ellipse((x-32,128,x+32,192), fill="white")
    draw.ellipse((232,320,280,368),fill="#8de8ff")
    img.save(path, sizes=[(k,k) for k in (16,24,32,48,64,128,256)])


def package():
    root = Path(__file__).resolve().parents[1]
    os.chdir(root)
    work = root / "runs" / "desktop-package"
    work.mkdir(parents=True, exist_ok=True)
    dist = root / "dist" / "desktop"
    badge(work / "app.ico")
    subprocess.run([sys.executable, "-X", "utf8", "-m", "unittest", "desktop.test_studio"], check=True)
    subprocess.run([sys.executable, "-X", "utf8", "-m", "desktop.launch", "--check"], check=True)
    args = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--windowed", "--onefile",
            "--log-level", "WARN", "--name", "WishBoard", "--icon", str(work / "app.ico"),
            "--workpath", str(work / "build"), "--specpath", str(work), "--distpath", str(dist),
            "--paths", str(root), "--hidden-import", "wishboard.api",
            "--add-data", str(root / "desktop" / "ui") + os.pathsep + "desktop/ui",
            "--add-data", str(root / "wishboard" / "eda") + os.pathsep + "wishboard/eda"]
    from desktop.studio import EXAMPLES
    for name in EXAMPLES:
        case = root / "examples" / name
        if (case / "manifest.json").is_file():
            from wishboard.api import verify
            if not verify(case)["ok"]:
                raise RuntimeError("示例检查失败 " + name)
            args += ["--add-data", str(case) + os.pathsep + "examples/" + name]
    subprocess.run([*args, str(root / "desktop" / "launch.py")], check=True)
    exe = dist / "WishBoard.exe"
    subprocess.run([str(exe), "--check"], check=True, timeout=90)
    print("Packaged and checked", exe)


if __name__ == "__main__":
    package()
