"""版本资源覆盖率显示。"""

def percent(done,total):
    """向下取整，避免最后一个对象缺失时显示 100%。"""
    if total<=0:return '未知'
    if done==total:return '100.00%'
    return f'{min(9999,done*10000//total)/100:.2f}%'
