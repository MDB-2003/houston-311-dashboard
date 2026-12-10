import json
from pathlib import Path
from release_lab.fixtures import bundle
from release_lab.manager import digest
root=Path('/opt/city'); hashes=[]
for release in ('a','b','c'):
    files=bundle(release, changed=release!='a', real_frontend=True)
    hashes.append(digest(files['private/fixture.csv']))
    for name,data in files.items():
        p=root/'bundles'/release/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
(root/'synthetic-hashes.json').write_text(json.dumps(sorted(set(hashes))))
