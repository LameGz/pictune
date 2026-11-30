import argparse
import sys
from pathlib import Path

from .color import FORMATS
from .config import RetouchConfig
from .runner import generate_demo_image, run_pipeline


def main(argv=None):
    cli = argparse.ArgumentParser(description="本地电影光影修图工作台")
    commands = cli.add_subparsers(dest="command",required=True)
    for command in ("run","batch","demo"):
        parser = commands.add_parser(command)
        if command!="demo":
            parser.add_argument("source",type=Path)
        parser.add_argument("-o","--out-dir",type=Path,required=True)
        for key,f in RetouchConfig.model_fields.items():
            name = "--"+key.replace("_","-")
            if key=="enable_cleanup":
                parser.add_argument(name,action="store_true")
            else:
                converter = str if key in {"theta_deg","backend"} else type(f.default)
                parser.add_argument(name,type=converter,default=f.default,metavar=key.upper())
        if command=="run":
            parser.add_argument("--subject-mask",type=Path)
    serve = commands.add_parser("serve")
    serve.add_argument("--host",default="127.0.0.1")
    serve.add_argument("--port",type=int,default=8765)
    args = cli.parse_args(argv)
    if args.command=="serve":
        import uvicorn
        uvicorn.run("server.app:app",host=args.host,port=args.port)
        return 0
    try:
        config = RetouchConfig(**{k:getattr(args,k) for k in RetouchConfig.model_fields})
        if args.command=="batch":
            sources = sorted(p for p in args.source.iterdir() if p.is_file() and p.suffix.lower() in FORMATS)
            if not sources:
                raise ValueError("输入目录中没有支持的图像")
        elif args.command=="demo":
            args.out_dir.mkdir(parents=True,exist_ok=True)
            source = args.out_dir/"demo_source.tif"
            generate_demo_image(source)
            sources = [source]
        else:
            sources = [args.source]
        code = 0
        for path in sources:
            dest = args.out_dir/path.name if args.command=="batch" else args.out_dir
            try:
                report = run_pipeline(path,dest,config,getattr(args,"subject_mask",None))
                print(f"{report['status'].upper()} | {dest} | {report['seconds']:.2f} s | {report['issues']}")
                if report["status"]!="pass":
                    code = max(code,2)
            except Exception as exc:
                if args.command!="batch":
                    raise
                print(f"{path} | {exc}",file=sys.stderr)
                code = 3
        return code
    except (OSError,ValueError) as exc:
        cli.exit(1,f"{exc}\n")
