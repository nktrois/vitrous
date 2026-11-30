"""Native launcher; Python standard library, loopback only."""
import argparse
import os
from pathlib import Path
import sys
import webbrowser

ROOT=Path(__file__).resolve().parents[1]


def default_data():
    if os.name=='nt':
        return Path(os.environ.get('LOCALAPPDATA',Path.home()/'AppData/Local'))/'Vitrous/data'
    return Path(os.environ.get('XDG_DATA_HOME',Path.home()/'.local/share'))/'vitrous'


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data',type=Path,default=None)
    parser.add_argument('--port',type=int,default=None)
    parser.add_argument('--no-browser',action='store_true')
    args=parser.parse_args()
    if sys.version_info<(3,11):parser.error('Python 3.11 or newer is required.')
    if args.data is not None:os.environ['ATELIER_DATA']=str(args.data.resolve())
    else:os.environ.setdefault('ATELIER_DATA',str(default_data()))
    if args.port is not None:os.environ['ATELIER_PORT']=str(args.port)
    port=int(os.environ.get('ATELIER_PORT','8771'))
    os.environ.setdefault('ATELIER_PUBLIC_URL',f'http://localhost:{port}')
    os.umask(0o077)
    sys.path.insert(0,str(ROOT/'app'))
    from server import App,Server
    import access,runtime
    access.ensure_for_remote(os.environ['ATELIER_DATA'],runtime.ALLOWED_HOSTS)
    app=App(os.environ['ATELIER_DATA'],False)
    http=None
    try:
        http=Server(('127.0.0.1',port),app)
        app.start()
        url=f'http://localhost:{port}/'
        print('Vitrous: '+url,flush=True)
        print('Data: '+str(app.data),flush=True)
        print('Press Ctrl+C to stop the application.',flush=True)
        if not args.no_browser:webbrowser.open(url)
        http.serve_forever()
    except KeyboardInterrupt:
        pass
    except OSError as error:
        print('Cannot listen on loopback. Check that the port is free: '+str(error),file=sys.stderr)
        return 1
    finally:
        app.close()
        if http is not None:http.server_close()
    return 0


if __name__=='__main__':raise SystemExit(main())
