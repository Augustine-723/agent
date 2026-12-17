"""One course-interface evaluation episode on an existing Intersection checkpoint."""
import argparse
import json
import os
from pathlib import Path
import sys

os.environ.setdefault('SDL_VIDEODRIVER','dummy')
os.environ.setdefault('SDL_AUDIODRIVER','dummy')
os.environ.setdefault('PYGAME_HIDE_SUPPORT_PROMPT','1')


def smoke(seed,steps):
    sys.path.insert(0,str(Path.cwd()))
    import numpy as np
    import tensorflow as tf
    import test_model as course

    env=course.gym.make(course.ENV_ID,config=course.ENV_CONFIG)
    try:
        agent=course.Agent(env.action_space,env.observation_space)
        path=Path(course.MODEL_PATH)
        if not path.is_dir():raise RuntimeError('Course model directory missing')
        default_weight=path/'best_model.keras'
        if not default_weight.is_file():raise RuntimeError('Missing submission/models/best_model.keras')
        if not agent.load(str(path)):raise RuntimeError('Agent.load failed')
        obs,_=env.reset(seed=seed)
        agent.reset()
        shape=tuple(np.asarray(obs).shape)
        if shape!=(4,64,64):raise RuntimeError(f'Unexpected course observation shape: {shape}')
        reward=0.0
        crashed=False
        terminated=truncated=False
        info={}
        for n in range(1,steps+1):
            action=int(agent.act(obs))
            if not env.action_space.contains(action):raise RuntimeError(f'Invalid action {action}')
            obs,r,terminated,truncated,info=env.step(action)
            reward+=float(r)
            crashed|=bool(info.get('crashed',False))
            if n==1 or n%20==0 or terminated or truncated:
                print(f'seed={seed} step={n} action={action} reward={reward:.3f} crashed={crashed}',flush=True)
            if terminated or truncated:break
        vehicle=env.unwrapped.vehicle
        arrived=getattr(env.unwrapped,'has_arrived',None)
        result={'seed':seed,'steps':n,'reward':reward,'crashed':crashed,'terminated':bool(terminated),
                'truncated':bool(truncated),'ended':bool(terminated or truncated),
                'arrived':bool(arrived(vehicle)) if callable(arrived) else None,
                'shape':list(shape),'actions':int(env.action_space.n),'env':course.ENV_ID,
                'checkpoint':str(default_weight),'tensorflow':tf.__version__,
                'gpu_devices':[d.name for d in tf.config.list_physical_devices('GPU')]}
        Path('out').mkdir(exist_ok=True)
        Path('out/smoke.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
        print(json.dumps(result),flush=True)
    finally:env.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--seed',type=int,default=1000)
    parser.add_argument('--steps',type=int,default=400)
    args=parser.parse_args()
    if not 1<=args.steps<=10000:parser.error('steps out of range')
    smoke(args.seed,args.steps)
