import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'recovery'))
from reindex import *
import sys
reset()
for i in range(16):
    p=data/f'{i:02x}00000001.idx'
    b=p.read_bytes()
    n=int.from_bytes(b[32:36],'little')
    rows=[b[j:j+18] for j in range(40,40+n,18)]
    if i<8:
        if i==7:
            rows=[r for r in rows if r[:9].hex()=='7e39145277ae9f3412']+[rows[0]]
            rows.sort()
        else:
            rows=rows[:[1,2,100,1000,10000,30000,45000][i]]
    hi=lo=0
    for row in rows:
        if i in (8,9):
            hi,lo=lookup(row,hi)
        elif i in (10,11):
            hi,lo=lookup(row,lo,hi)
        elif i in (12,13):
            hi,lo=lookup(row,lo)
        else:
            hi,lo=lookup(row,hi,lo)
    if i in (9,11,13,15):
        hi=lo
    out=b[:32]+struct.pack('<II',len(rows)*18,hi)+b''.join(rows)
    p.write_bytes(out.ljust((len(out)+65535)//65536*65536,b'\0'))
