"""Duo's separate GPU check and seed-paired research harness."""

import argparse
import csv
import json
from pathlib import Path
import sys


def write(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')


def device_probe(output):
    import importlib.metadata
    import shutil
    import subprocess
    import tensorflow as tf

    physical=tf.config.list_physical_devices('GPU')
    report={'python':sys.version.split()[0],'executable':sys.executable,
            'tensorflow':tf.__version__,'physical_gpu':[d.name for d in physical],
            'cuda_build':bool(tf.test.is_built_with_cuda()),'gpu_verified':False,
            'runtime_nvidia_packages':sorted(
                f'{d.metadata["Name"]}=={d.version}' for d in importlib.metadata.distributions()
                if (d.metadata.get('Name') or '').casefold().startswith('nvidia-')),
            'nvidia_smi':[]}
    if shutil.which('nvidia-smi'):
        try:
            p=subprocess.run(['nvidia-smi','--query-gpu=name,driver_version','--format=csv,noheader'],
                             capture_output=True,text=True,check=True,timeout=10)
            report['nvidia_smi']=p.stdout.strip().splitlines()
        except (OSError,subprocess.SubprocessError) as e:report['nvidia_smi_error']=str(e)
    try:
        selected='/GPU:0' if physical else '/CPU:0'
        tf.config.set_soft_device_placement(False)
        with tf.device(selected):
            value=tf.linalg.matmul(tf.constant([[1.,2.],[3.,4.]]),tf.constant([[5.,6.],[7.,8.]]))
        result=value.numpy().tolist()
        if result!=[[19.,22.],[43.,50.]]:raise RuntimeError('TensorFlow matmul checksum mismatch')
        report.update(device=value.device,matmul=result,gpu_verified='GPU:0' in value.device)
        if physical and not report['gpu_verified']:raise RuntimeError('GPU tensor placement was not verified')
    except Exception as e:report['error']=str(e)
    if not report['gpu_verified']:
        report['next_check']='核對這個 Python 的 TensorFlow CUDA build、CUDA 相依套件、CUDA_VISIBLE_DEVICES 及 nvidia-smi。'
    write(output,report)
    print(json.dumps(report,ensure_ascii=False),flush=True)


def route_at_reset(env):
    # Route is used exclusively for reporting, never passed to the policy.
    route=getattr(env.unwrapped.vehicle,'route',None)
    if not route:return None,None
    origin,destination=env.unwrapped.vehicle.lane_index[0],route[-1][1]
    if not (str(origin).startswith('o') and str(destination).startswith('o')):return None,None
    try:direction={1:'left',2:'straight',3:'right'}.get((int(destination[1:])-int(origin[1:]))%4)
    except ValueError:direction=None
    return f'{origin}->{destination}',direction


def paired(output,episodes,start,candidate=None):
    import numpy as np
    import tensorflow as tf

    sys.path.insert(0,str(Path.cwd()))
    import test_model as course

    if course.ENV_ID!='intersection-v0':raise RuntimeError('Unexpected course environment')
    env=course.gym.make(course.ENV_ID, config=course.ENV_CONFIG)
    rows=[]
    try:
        if getattr(env.action_space,'n',None)!=3:raise RuntimeError('Unexpected action space')
        agents={}
        for mode,model in [('baseline',course.MODEL_PATH),*([('candidate',candidate)] if candidate else [])]:
            agent=course.Agent(env.action_space,env.observation_space)
            if not agent.load(model):raise RuntimeError('Model load failed')
            agents[mode]=agent
        if candidate:
            a,b=[agents[k].model for k in ('baseline','candidate')]
            signature=lambda model:[tuple(t.shape)[1:] for t in model.inputs]
            if signature(a)!=signature(b):
                raise RuntimeError('Candidate changed the recurrent input signature')
            if not any(isinstance(layer,tf.keras.layers.LSTM) for layer in b.layers):
                raise RuntimeError('Candidate does not preserve the LSTM core')
        for seed in range(start,start+episodes):
            for mode in ('baseline','candidate' if candidate else 'reset_lstm'):
                agent=agents[mode] if mode!='reset_lstm' else agents['baseline']
                observation,_=env.reset(seed=seed)
                agent.reset()
                if np.asarray(observation).shape!=(4,64,64):raise RuntimeError('Unexpected observation shape')
                if not isinstance(getattr(agent,'_state',None),(tuple,list)) or len(agent._state)!=2:
                    raise RuntimeError('Agent has no identifiable h/c state for controlled ablation')
                route,direction=route_at_reset(env)
                crashed=False
                steps=0
                reward=0.0
                terminated=truncated=False
                while steps<400 and not (terminated or truncated):
                    if mode=='reset_lstm':
                        agent._state=[tf.zeros_like(tensor) for tensor in agent._state]
                    action=int(agent.act(observation))
                    if not env.action_space.contains(action):raise RuntimeError('Agent emitted invalid action')
                    observation,r,terminated,truncated,info=env.step(action)
                    crashed|=bool(info.get('crashed',False))
                    reward+=float(r)
                    steps+=1
                reached=getattr(env.unwrapped,'has_arrived',None)
                if not callable(reached):raise RuntimeError('Arrival decision unavailable')
                arrived=bool(reached(env.unwrapped.vehicle))
                rows.append(dict(seed=seed,mode=mode,route=route,direction=direction,steps=steps,
                                 reward=reward,crashed=crashed,arrived=arrived,success=arrived and not crashed,
                                 terminated=bool(terminated),truncated=bool(truncated)))
                print(f'{mode} {seed} {direction} arrival={arrived} crash={crashed} steps={steps}',flush=True)
    finally:env.close()
    for a,b in zip(rows[::2],rows[1::2]):
        if (a['seed'],a['route'])!=(b['seed'],b['route']):raise RuntimeError('Paired routes or seeds changed')
    dest=Path(output)
    with dest.with_suffix('.csv').open('w',encoding='utf-8',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    def aggregate(pairs):
        group='candidate' if candidate else 'reset_lstm'
        return {'pairs':len(pairs),'baseline_success':sum(a['success'] for a,b in pairs),
                group+'_success':sum(b['success'] for a,b in pairs),
                ('lost' if candidate else 'lost_when_reset'):sum(a['success'] and not b['success'] for a,b in pairs),
                ('rescued' if candidate else 'gained_when_reset'):sum(b['success'] and not a['success'] for a,b in pairs),
                'baseline_collisions':sum(a['crashed'] for a,b in pairs),
                group+'_collisions':sum(b['crashed'] for a,b in pairs)}
    all_pairs=list(zip(rows[::2],rows[1::2]))
    left=[(a,b) for a,b in all_pairs if a['direction']=='left']
    write(dest,{'seed_start':start,'seed_end':start+episodes-1,'all_routes':aggregate(all_pairs),
                'left':aggregate(left),'unknown_routes':sum(a['direction'] is None for a,b in all_pairs),
                'intervention':'Paired candidate checkpoint using the original Agent.' if candidate else
                 'Each step zeros only the recurrent h/c; original weights, images and Agent interface are used.',
                'scope':'Development seeds only; no performance promotion.'})


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['gpu','paired'])
    parser.add_argument('output')
    parser.add_argument('--episodes',type=int,default=24,choices=range(1,129),metavar='1..128')
    parser.add_argument('--seed',type=int,default=48300)
    parser.add_argument('--candidate')
    args=parser.parse_args()
    if args.action=='gpu':device_probe(args.output)
    else:paired(args.output,args.episodes,args.seed,args.candidate)
