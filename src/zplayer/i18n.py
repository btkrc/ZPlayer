"""大厅翻译和播放进程共用的语言偏好。"""
import ctypes
from pathlib import Path
import re
from PySide6.QtCore import QCoreApplication, QLocale, QSettings, QTranslator

UI = Path(__file__).resolve().parents[2] / 'ui'


def _windows_ui_locale():
    """读取当前用户的 Windows 显示语言，避免受日期、数字等区域格式影响。"""
    kernel = ctypes.WinDLL('kernel32')
    get_language = kernel.GetUserDefaultUILanguage
    get_language.restype = ctypes.c_ushort
    language_id = get_language()
    # Windows 可能把 0 当作默认区域，必须在转换前排除空值。
    if not language_id:
        return None
    name = ctypes.create_unicode_buffer(85)  # LOCALE_NAME_MAX_LENGTH
    if not kernel.LCIDToLocaleName(language_id, name, len(name), 0) or not name.value:
        return None
    return QLocale(name.value)


def initial_language(settings, locale=None):
    """仅在没有有效偏好时识别语言，并保存首次选择，包括失败时的英文回退。"""
    saved = settings.value('language')
    if saved in ('zh', 'en'):
        return saved
    code = 'en'
    try:
        if locale is None:
            locale = _windows_ui_locale()
        if locale is not None and locale.language() == QLocale.Language.Chinese:
            code = 'zh'
    except Exception:
        # 系统语言识别失败不应阻止大厅或独立播放进程启动。
        code = 'en'
    settings.setValue('language', code)
    settings.sync()
    return code


def ui_settings():
    """大厅与独立播放进程共用同一份语言偏好。"""
    return QSettings(str(UI.parent/'runtime'/'ui.ini'), QSettings.IniFormat)


def game_locale():
    """在实际启动前读取一次，保证本次启动的配置和检查使用同一个值。"""
    code = initial_language(ui_settings())
    return {'zh': 'zhCN', 'en': 'enUS'}[code]


class Language:
    def __init__(self, engine, settings=None, locale=None):
        self.engine = engine
        self.settings = settings or ui_settings()
        self.translator = QTranslator(engine)
        if not self.translator.load(str(UI/'en.qm')):
            raise RuntimeError('Cannot load ui/en.qm')
        self.code = 'zh'
        self.apply(initial_language(self.settings, locale))

    def apply(self, code):
        if code == self.code:
            return
        app = QCoreApplication.instance()
        self.code = code
        if code == 'en':
            app.installTranslator(self.translator)
        else:
            app.removeTranslator(self.translator)
        self.engine.setUiLanguage(code)
        self.engine.retranslate()

    def toggle(self):
        self.apply('zh' if self.code == 'en' else 'en')
        self.settings.setValue('language', self.code)
        self.settings.sync()


# 子进程发送的消息仍使用原始中文，只有显示层解析带参数的消息。
_TEMPLATES = (
    '注销版本 %1？将移除登记、资源引用和校验记录，保留录像、收藏、备注和共享资源。有录像时可重新登记，否则该版本将从列表移除。',
    '共享库中有 %1 个版本缺少资源',
    '清理版本 %1 的 %2 个独占对象，预计释放 %3 MiB。保留共享资源、版本登记和录像。再次组装前需重新下载，历史资源可能不再可用。',
    '卸载版本 %1，预计释放 %2 GiB。保留共享资源、原始资源库和录像。重新组装需要原始资源库及临时空间。',
    '正在解析  %1 / %2', '版本 %1 需传输约 %2 GiB，失败重试可能增加流量。下载后可增量组装。',
    '已提交共享客户端任务 %1', '本地地图库缺少 %1', '校验并写入 %1 / %2',
    '后台任务失败，请查看 runtime/jobs/%1.log', '任务未完成，已保留进度。详情见 %1',
    '大厅信息不可用 %1', '追踪数据不完整 %1', '模式 %1', '共享库增量已复核  %1 个对象',
    '增量缺失 %1 项，可续传', '合并下载  %1', '读取任务进度失败 %1', '引擎内容不符 %1',
    '切换器退出码 %1',
    '待补验 %1',
    '请先增量组装 %1',
    '计划对象数量不符 %1',
    '版本校验报告不完整 %1',
    '引擎校验失败 %1',
    '引擎摘要不符 %1',
    '禁止覆盖已有资源 %1',
    '路径异常或目标已存在 %1',
    '校验失败 %1',
    '有 %1 个对象待补验，超过本次上限。已保留待校验状态。',
    '有效记录 %1 本轮补验 %2 完整版本 %3',
)
_PATTERNS = [(re.compile(re.sub(r'%\d', '(.+?)', re.escape(s))), s) for s in _TEMPLATES]


def localized(text, language):
    if text and text.startswith('ProtocolError '):
        text = text.removeprefix('ProtocolError ')
    if language != 'en' or not text:
        return text
    translate = QCoreApplication.translate
    value = translate('ZPlayer', text)
    if value != text:
        return value
    # 解析器会附加异常类名，后台核算消息则以版本号开头。
    prefix = re.fullmatch(r'((?:[a-zA-Z]+Error:?|[0-9]{4,8}) +)(.+)', text)
    if prefix:
        return prefix[1] + localized(prefix[2], language)
    for pattern, template in _PATTERNS:
        match = pattern.fullmatch(text)
        if match:
            result = translate('ZPlayer', template)
            return re.sub(r'%(\d)', lambda m: translate('ZPlayer', match.group(int(m[1]))), result)
    return text
