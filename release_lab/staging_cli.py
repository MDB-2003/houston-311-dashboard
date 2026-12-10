"""Manual staging commands; preparation/build never select a release."""
import argparse
import json
import sys
from .manager import encoded
from .staging import StagingManager, prepare, build
from .runtime import Workers, Gateway


def serve(manager,legacy):
    workers=Workers(manager);gateway=None
    try:
        gateway=Gateway(manager,workers,legacy=legacy)
        refs={p.name:manager.validate(p.name) for p in (manager.root/'releases').iterdir() if p.is_dir()}
        meta={r:json.loads((manager.root/'releases'/r/'app/src/data/summary.json').read_bytes()) for r in refs}
        print(json.dumps({'url':gateway.url,'root':str(manager.root),'refs':refs,'meta':meta,'state':manager.state()}),flush=True)
        for line in sys.stdin:
            command=json.loads(line);action=command['action']
            if action=='exit':break
            try:
                before=manager.state()
                if action=='activate':
                    release=command['release'];ref=manager.validate(release);workers.start(ref)
                    result=manager.activate(release,command['generation'],workers.preflight)
                elif action=='rollback':
                    workers.start(before['rollback'])
                    result=manager.rollback(command['generation'],workers.preflight)
                elif action=='stop':workers.stop(command['release']);result=manager.state()
                elif action=='restart':workers.start(manager.validate(command['release']));result=manager.state()
                else:raise ValueError('Unknown manual staging action')
                manager.audit('manual-'+action,result=result)
                print(json.dumps({'ok':True,'state':result}),flush=True)
            except Exception as error:
                manager.audit('manual-action-failed',action=action,error=type(error).__name__)
                print(json.dumps({'ok':False,'error':type(error).__name__}),flush=True)
    finally:
        if gateway:gateway.close()
        workers.close()  # Artifacts and all receipts deliberately retained.


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='action',required=True)
    sub.add_parser('init')
    p=sub.add_parser('prepare');p.add_argument('root');p.add_argument('raw');p.add_argument('--download-report')
    p=sub.add_parser('build');p.add_argument('root');p.add_argument('release');p.add_argument('preparation')
    p=sub.add_parser('serve');p.add_argument('root');p.add_argument('--legacy',default='a')
    args=parser.parse_args()
    if args.action=='init':print(json.dumps({'root':str(StagingManager.create().root)}));return
    manager=StagingManager(args.root)
    if args.action=='prepare':print(json.dumps({'preparation':str(prepare(manager,args.raw,args.download_report)),'activated':False}))
    elif args.action=='build':print(json.dumps({'release':build(manager,args.release,args.preparation),'activated':False}))
    else:serve(manager,args.legacy)


if __name__=='__main__':main()
