"""QML 测试共用的临时资源。"""
import re
from pathlib import Path
from PySide6.QtGui import QImage


def artwork(folder):
    """用透明占位图加载真实界面，避免读取本机提取的游戏素材。"""
    image=QImage(2,2,QImage.Format.Format_ARGB32)
    image.fill(0)
    qml=Path(__file__).resolve().parents[1]/'ui/Main.qml'
    for name in set(re.findall(r'art\s*\+\s*"([\w.-]+\.png)"',qml.read_text('utf8'))):
        if not image.save(str(folder/name)):
            raise OSError(f'无法生成测试图片 {name}')
    return folder.as_uri()+'/'
