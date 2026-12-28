import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'recovery'))
from recover import *
folder=home/'client'
for path,e,c,b in [('Versions/Base77692/HeroesOfTheStorm_x64.exe','bbed81d17d8844cc954ef19fd58b20a3','a7cf0ca8acae4514665adaf86fd0667f',None),('Support64/HeroesSwitcher_x64.exe','2e4690cce7d35c0ffb6d3f9235d57097','4e32b5f4073aea4a3ce1a9ec2cb1771e','038e8000b24b6d773086512cd679031d.range')]:
 d=fetch(e,c) if not b else decode((cache/b).read_bytes(),e,c)
 p=folder/path
 p.parent.mkdir(exist_ok=True,parents=True)
 if not p.exists():
  p.write_bytes(d)
 print(path,hashlib.sha256(d).hexdigest())
 print([t for t in re.findall(rb'[ -~]{4,90}',d) if b'HeroesData' in t or b'build.info' in t or b'.build.db' in t or b'.build.config' in t][:12])
