"""Disposable fixture-only lab. JSON commands on stdin; never accepts source paths."""
import json
import shutil
import sys
from .fixtures import bundle
from .manager import Manager
from .runtime import Workers, Gateway


def main():
    manager=Manager.create(); workers=Workers(manager); gateway=None
    try:
        refs={r:manager.seal(r,bundle(r,changed=r=='b',real_frontend=True)) for r in ('a','b')}
        for ref in refs.values(): workers.start(ref)
        manager.activate('a',0,workers.preflight)
        gateway=Gateway(manager,workers)
        print(json.dumps({'url':gateway.url,'refs':refs,'root':str(manager.root)}),flush=True)
        for line in sys.stdin:
            command=json.loads(line)
            action=command['action']
            if action=='activate': manager.activate(command['release'],manager.state()['generation'],workers.preflight)
            elif action=='rollback': manager.rollback(manager.state()['generation'],workers.preflight)
            elif action=='stop': workers.stop(command['release'])
            elif action=='restart': workers.start(refs[command['release']])
            elif action=='exit': break
            else: raise ValueError('Unsupported lab command')
            print(json.dumps({'ok':True,'state':manager.state()}),flush=True)
    finally:
        if gateway: gateway.close()
        workers.close()
        for path in manager.root.rglob('*'):
            if path.is_dir(): path.chmod(0o700)
        shutil.rmtree(manager.root)


if __name__=='__main__': main()
