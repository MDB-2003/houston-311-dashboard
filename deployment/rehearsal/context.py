"""Create an allowlisted Docker context; never send data, environment or secrets."""
from pathlib import Path
import shutil
import tempfile
root=Path(__file__).resolve().parents[2]
dest=Path(tempfile.mkdtemp(prefix='city-signals-docker-context-'))
for name in ['src','backend/app','backend/docs','release_lab','scripts','deployment/rehearsal']:
    for p in (root/name).rglob('*'):
        if not p.is_file() or '__pycache__' in p.parts or p.suffix=='.pyc' or p.name=='summary.json':continue
        q=dest/p.relative_to(root);q.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,q)
for name in ['package.json','package-lock.json','index.html','vite.config.ts','README.md','backend/requirements.txt','public/favicon.svg','tests/fixtures/requests.csv']:
    q=dest/name;q.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(root/name,q)
shutil.copyfile(root/'deployment/rehearsal/Dockerfile',dest/'Dockerfile')
print(dest)
