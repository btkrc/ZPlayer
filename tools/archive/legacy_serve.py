"""早期预览实验，仅供研究，不由正式播放路径调用。"""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'recovery'))
from offline import folder,home,launch
def preview_replay(dest,serve=True):
    if serve:
        sys.path.insert(0,str(home/'tools/archive'))
        import preview
        preview.client=folder
        preview.log=folder/'requests.log'
        import threading
        with preview.ThreadingHTTPServer(('127.0.0.1',80),preview.Handler) as srv:
            srv.store=preview.Library()
            threading.Thread(target=srv.serve_forever,daemon=True).start()
            try:
                return launch(dest)
            finally:
                srv.shutdown()
    return launch(dest)
