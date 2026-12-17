"""Read-only, version-separated research evidence and checkpoint provenance."""
import csv
import hashlib
import io
import json
from pathlib import PurePosixPath
import re
import stat
import zipfile

import workspace11 as ws

PRIORITY=(
    'CONTINUATION.md','RESULTS.md','evidence/default_model.json',
    'evidence/continuation/selection.json','research_archive/final_CC_continuation.zip',
    'research_archive/final_CC_visual_control_trials.zip','research_archive/final_CC_left_multi_round.zip',
)
MODEL_HASH='5f78f930283df28affc3fa0c26d6b8b597de7ee9e129c3ce1aad630cd56a6051'
CURATED_ARCHIVES=('continuation','visual_control','left_multi_round','success_full')


def sha(path):
    h=hashlib.sha256()
    with ws.secure_open(path) as f:
        while chunk:=f.read(1024**2):h.update(chunk)
    return h.hexdigest()


def valid_member(info):
    if info.is_dir() or info.flag_bits&1 or stat.S_IFMT(info.external_attr>>16) not in (0,stat.S_IFREG):
        return False
    try:return ws.accepted(info.filename)
    except ValueError:return False


def versioned_text(entries,name,limit):
    if '!' not in name:
        path=entries.get(name)
        if path is None or PurePosixPath(name).suffix.lower() not in ws.TEXT:raise ValueError('找不到文字檔案：'+name)
        return ws.read_text(path,limit)
    archive,member=name.split('!',1)
    if archive not in entries or not archive.lower().endswith('.zip') or PurePosixPath(member).suffix.lower() not in ws.TEXT:
        raise ValueError('找不到歷史檔案：'+name)
    with ws.secure_open(entries[archive]) as backing,zipfile.ZipFile(backing) as z:
        # Reject ambiguous archive members and read only the requested bounded stream.
        matches=[x for x in z.infolist() if x.filename.casefold()==member.casefold()]
        if len(matches)!=1 or matches[0].filename!=member or not valid_member(matches[0]):
            raise ValueError('歷史檔案路徑不安全或模糊：'+name)
        if matches[0].file_size>16*1024**2:
            raise ValueError('歷史文字檔案超出讀取上限：'+name)
        with z.open(matches[0]) as f:return f.read(limit).decode('utf-8-sig',errors='replace')


def parse_episodes(text):
    result={}
    for row in csv.DictReader(io.StringIO(text)):
        if 'route' not in row or 'outcome' not in row or 'seed' not in row:return {}
        try:seed=int(row['seed'])
        except (ValueError,TypeError):return {}
        if seed in result or not row['route']:return {}
        result[seed]=(row['route'],row['outcome'])
    return result


def left_turn(route):
    match=re.fullmatch(r'o([0-3])->o([0-3])',route)
    return bool(match and (int(match[2])-int(match[1]))%4==1)


def compare(reference,candidate):
    if (not reference or reference.keys()!=candidate.keys()
            or any(reference[k][0]!=candidate[k][0] for k in reference)):
        return None
    seeds=sorted(reference)
    def metrics(keys):
        before=[reference[k][1]=='success' for k in keys]
        after=[candidate[k][1]=='success' for k in keys]
        return {'episodes':len(keys),'baseline_success':sum(before),'candidate_success':sum(after),
                'rescued':sum(not a and b for a,b in zip(before,after)),
                'lost':sum(a and not b for a,b in zip(before,after)),
                'baseline_collisions':sum(reference[k][1]=='collision' for k in keys),
                'candidate_collisions':sum(candidate[k][1]=='collision' for k in keys)}
    return {'seeds':seeds,'overall':metrics(seeds),'left':metrics([k for k in seeds if left_turn(reference[k][0])])}


def catalog(entries):
    models={n:sha(p) for n,p in entries.items() if n.endswith('.keras')}
    data={}
    archives={}
    candidates={}
    metadata={}
    failures={}
    priorities=[n for n in PRIORITY if n in entries]
    for name in priorities:
        if not name.endswith('.zip'):
            metadata[name]=versioned_text(entries,name,5500)
    for name,path in entries.items():
        leaf=PurePosixPath(name)
        if leaf.name=='episodes.csv' and ('test' in leaf.parts or 'course' in leaf.parts):
            if path.stat().st_size<=2*1024**2:
                rows=parse_episodes(versioned_text(entries,name,2*1024**2))
                if rows: data[name]=rows
        if not name.lower().endswith('.zip'):continue
        try:
            with ws.secure_open(path) as backing,zipfile.ZipFile(backing) as z:
                if len(z.infolist())>ws.ENTRY_LIMIT:raise ValueError('ZIP 項目過多')
                used=set()
                index=[]
                for item in z.infolist():
                    if not valid_member(item):continue
                    key=item.filename.casefold()
                    if key in used:raise ValueError('ZIP 內有重複檔案路徑')
                    used.add(key)
                    member=item.filename
                    index.append(member)
                    if not any(label in name.lower() for label in CURATED_ARCHIVES):continue
                    path_parts=PurePosixPath(member)
                    if (path_parts.name=='episodes.csv' and ('test' in path_parts.parts or 'course' in path_parts.parts)
                            and item.file_size<=2*1024**2):
                        with z.open(item) as f:rows=parse_episodes(f.read(2*1024**2).decode('utf-8-sig',errors='replace'))
                        if rows:data[name+'!'+member]=rows
                    if (member.endswith('submission/models/best_model.keras') and item.file_size<=64*1024**2):
                        h=hashlib.sha256()
                        with z.open(item) as f:
                            while chunk:=f.read(1024**2):h.update(chunk)
                        candidates[name+'!'+member]=h.hexdigest()
                    if path_parts.name in ('CONTINUATION.md','RESULTS.md','default_model.json') or member.endswith('evidence/continuation/selection.json'):
                        with z.open(item) as f:metadata[name+'!'+member]=f.read(5000).decode('utf-8-sig',errors='replace')
                archives[name]=index
        except (OSError,ValueError,RuntimeError,NotImplementedError,zipfile.BadZipFile) as error:
            failures[name]=str(error)
    comparisons=[]
    # Compare outcomes within a version and an identical seed/route split only.
    for prefix in ('candidate','round3_best','risk','pace','combined'):
        endings=('/'+prefix+'/test/episodes.csv','/'+prefix+'/course/episodes.csv')
        for name,rows in data.items():
            suffix=next((v for v in endings if name.endswith(v)),None)
            if not suffix:continue
            for parent in ('previous','baseline'):
                baseline=name[:-len(suffix)]+suffix.replace('/'+prefix+'/', '/'+parent+'/',1)
                metrics=compare(data.get(baseline,{}),rows)
                if metrics:
                    comparisons.append(dict(candidate=name,baseline=baseline,**metrics))
                    break
    baseline_hash=models.get('submission/models/best_model.keras')
    local_selection=metadata.get('evidence/default_model.json','')
    try: local_selection=json.loads(local_selection)
    except ValueError: local_selection={}
    if not isinstance(local_selection,dict):local_selection={}
    match_sources=[n for n,h in candidates.items() if h==baseline_hash]
    return {'files':len(entries),'model_sha256':models,'archives':archives,'archive_errors':failures,
            'available_priorities':priorities,'missing_priorities':[n for n in PRIORITY if n not in entries],
            'collision_csv':[n for n in entries if n.endswith('.csv') and re.search('collision|replay|brake|conflict',n,re.I)],
            'metadata':metadata,'archive_checkpoint_sha256':candidates,'paired_comparisons':comparisons,
            'baseline':{'entry':'submission/models/best_model.keras','sha256':baseline_hash,
                        'known_frozen_hash':baseline_hash==MODEL_HASH,'matched_archives':match_sources,
                        'local_selection_label':local_selection.get('model'),
                        'identity_supported':bool(baseline_hash and (baseline_hash==MODEL_HASH or match_sources)),
                        'note':'凍結正式 test_model.py 載入的原權重。歷史候選僅在同種子、同路線下比較。缺少相同賽制與模型雜湊時，不推定歷史全域最優。'}}
