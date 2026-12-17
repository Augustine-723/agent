import re,collections,math,unicodedata
def norm(text):return unicodedata.normalize('NFKC',text).casefold()
def terms(text):
    text=norm(text)
    chunks=re.findall(r'[a-z0-9_]+|[\u3400-\u9fff]+',text)
    for word in chunks:
        if word.isascii() or len(word)==1:yield word
        else:
            for i in range(len(word)-1):yield word[i:i+2]
    for aliases in [('reward','獎勵','回饋函數'),('delay','延滯','延遲'),('observation','觀測','觀察空間'),('queue','排隊','佇列'),('learning rate','學習率'),('navigation','導航'),('collision','碰撞'),('signal','號誌'),('seed','種子'),('baseline','基準')]:
        if any(k in text for k in aliases):yield '@'+aliases[0]
def retrieve(d):
    q=d['q'].strip()
    if not q or len(q)>300:raise ValueError('請輸入 1 至 300 字的查詢')
    query=set(terms(q));docs=[];freq=collections.Counter()
    for note in d['notes'][:100]:
        body=note['body']
        for pos in range(0,len(body),750):
            span=body[pos:pos+900]
            words=list(terms(span));tf=collections.Counter(w for w in words if w in query)
            freq.update(tf.keys());docs.append((note['name'],span,pos,len(words),tf))
    avg=sum(x[3] for x in docs)/max(len(docs),1) or 1
    scored=[]
    for name,span,pos,n,tf in docs:
        score=sum(math.log(1+(len(docs)-freq[t]+.5)/(freq[t]+.5))*v*2.2/(v+1.2*(.25+.75*n/avg)) for t,v in tf.items())
        if score>0:scored.append((score,name,span,pos))
    return [dict(name=k,body=s,offset=i,score=round(v,3)) for v,k,s,i in sorted(scored,key=lambda t:-t[0])[:8]]
