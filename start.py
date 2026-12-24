"""一条命令启动录入台：python start.py

    --fhir 网址      写进这个 FHIR 服务器（例如 http://127.0.0.1:18080/fhir）；不给就把结果存成 FHIR 文件
    --no-model       不用本机大模型。规则认不出的行直接交给人
    --data 文件夹    数据放哪，默认 local_data/
    --port 端口      默认 8686
"""
import argparse
import os
import pathlib
import threading
import webbrowser

if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--fhir')
    ap.add_argument('--no-model', action='store_true')
    ap.add_argument('--data', default=str(pathlib.Path(__file__).parent / 'local_data'))
    ap.add_argument('--port', type=int, default=8686)
    ap.add_argument('--no-browser', action='store_true')
    a = ap.parse_args()

    import uvicorn

    from intake.app import create_app
    from intake.server import Server

    server = Server(a.fhir, token=os.environ.get('INTAKE_FHIR_TOKEN')) if a.fhir else None
    app = create_app(a.data, server, use_model=not a.no_model)
    url = f'http://127.0.0.1:{a.port}'
    print('录入台已启动：', url, '\n试用图片在 data/dev/img/，按 Ctrl+C 停止。')
    if not a.no_browser:
        threading.Timer(1.0, webbrowser.open, [url]).start()
    uvicorn.run(app, host='127.0.0.1', port=a.port, log_level='warning')
