"""从当前项目的运行文件生成可复现安装包及校验文件。"""

import hashlib
import re
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
NAME = "astrbot_plugin_essential"
FILES = (
    "main.py",
    "README.md",
    "_conf_schema.json",
    "metadata.yaml",
    "congrats.jpg",
    "uncongrats.jpg",
    "simhei.ttf",
    "resources/poke.py",
    "sleep_log.py",
)


def main():
    metadata = (ROOT / "metadata.yaml").read_text(encoding="utf-8")
    match = re.search(r"^version:\s*(v\d+\.\d+\.\d+)\s*$", metadata, re.MULTILINE)
    if not match or f"name: {NAME}" not in metadata.splitlines():
        raise ValueError("请检查 metadata.yaml 中的名称与版本")
    target = ROOT.parent / f"{NAME}_{match[1]}.zip"
    files = [ROOT / filename for filename in FILES]
    if any(
        source.is_symlink() or not source.is_file() or not source.resolve().is_relative_to(ROOT)
        for source in files
    ):
        raise ValueError("运行文件缺失或不是项目内的常规文件")
    content = {
        f"{NAME}/{source.relative_to(ROOT).as_posix()}": source.read_bytes()
        for source in sorted(files)
    }
    with ZipFile(target, "w") as archive:
        for name, data in content.items():
            info = ZipInfo(name)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data, ZIP_DEFLATED)
    with ZipFile(target) as archive:
        if archive.testzip() or archive.namelist() != list(content):
            raise RuntimeError("安装包结构或校验失败")
        for name, data in content.items():
            if archive.read(name) != data:
                raise RuntimeError(f"文件内容与源码不符：{name}")
    checksum = hashlib.sha256(target.read_bytes()).hexdigest()
    target.with_suffix(".zip.sha256").write_text(f"{checksum}  {target.name}\n", encoding="utf-8")
    print(f"{target.name}  {len(content)} files  SHA-256 {checksum}")


if __name__ == "__main__":
    main()
