import os, signal, subprocess, sys, time

env = os.environ.copy()
env['DISPLAY'] = ':99'
procs = []

def stop(*_):
    for p in reversed(procs):
        if p.poll() is None:
            p.terminate()
    for p in reversed(procs):
        try:
            p.wait(timeout=3)
        except Exception:
            p.kill()
    sys.exit(0)

signal.signal(signal.SIGTERM, stop)
signal.signal(signal.SIGINT, stop)

procs.append(subprocess.Popen(['Xvfb', ':99', '-screen', '0', '1280x800x24', '-nolisten', 'tcp']))
time.sleep(1.0)
procs.append(subprocess.Popen(['openbox'], env=env))
procs.append(subprocess.Popen(['x11vnc', '-display', ':99', '-localhost', '-rfbport', '5900', '-forever', '-shared', '-nopw', '-noxdamage'], env=env))
procs.append(subprocess.Popen(['websockify', '--web=/usr/share/novnc', '127.0.0.1:6080', '127.0.0.1:5900'], env=env))

while True:
    for p in procs:
        if p.poll() is not None:
            stop()
    time.sleep(1.0)
