"""Verify one TensorFlow GPU operation with the same loader used by Duo."""

import argparse
import json
from pathlib import Path
import subprocess
import tempfile

import execution11


def check(interpreter):
    binary=Path(interpreter).expanduser().absolute()
    if not binary.is_file():
        return {'gpu_verified':False,'error':'找不到指定的 Python 解譯器'}
    config={'gpu':'auto'}
    spec={'requirements':[],'modules':['tensorflow'],'family':'tensorflow'}
    with tempfile.TemporaryDirectory(prefix='duo-gpu-check-') as folder:
        location=Path(folder)
        hosts=execution11.hardware()
        try:
            probe,overrides=execution11.native_probe(str(binary),config,spec,location,hosts)
        except execution11.Blocked as e:
            return {'python':str(binary),'gpu_verified':False,'nvidia_smi':hosts,'error':str(e)}
        result={'python':str(binary),'nvidia_smi':hosts,**probe,'gpu_verified':False}
        if not probe['gpu'].get('tensorflow'):return result
        output=location/'gpu.json'
        process=subprocess.run([str(binary),'-I',str(Path(__file__).with_name('intersection12_eval.py')),
                                'gpu',str(output)],cwd=location,
                               env={**execution11.env_for(config),**overrides},
                               capture_output=True,text=True,errors='replace',timeout=90)
        if output.is_file():
            result.update(json.loads(output.read_text(encoding='utf-8')))
        if process.returncode:
            result.update(gpu_verified=False,error=process.stderr[-1200:])
        return result


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('python',help='本機 TensorFlow 環境的解譯器完整路徑')
    args=parser.parse_args()
    try:report=check(args.python)
    except (OSError,ValueError,subprocess.SubprocessError) as e:report={'gpu_verified':False,'error':str(e)}
    print(json.dumps(report,ensure_ascii=False,indent=2))
    raise SystemExit(0 if report.get('gpu_verified') else 1)
