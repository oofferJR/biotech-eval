"""python -m api [--host 127.0.0.1] [--port 8000]"""

import argparse

import uvicorn


def main(argv=None):
    from main import load_config
    from api.app import create_app

    parser = argparse.ArgumentParser(description="Serve the read-only Biotech Evaluation API")
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8000)
    args = parser.parse_args(argv)
    uvicorn.run(create_app(load_config()), host=args.host, port=args.port)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
